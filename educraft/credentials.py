"""Optional API key storage in the signed-in Windows user's credential vault."""

from ctypes import POINTER, Structure, byref, cast, string_at, wintypes
from hashlib import sha256
from os import name
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from .api import DB, Owner


router = APIRouter(prefix="/api/model-settings/credentials")
CloudProvider = Literal["deepseek", "openai"]
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class Credential(Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", POINTER(wintypes.BYTE)), ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", wintypes.LPVOID), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


class KeyInput(BaseModel):
    key: SecretStr = Field(min_length=1, max_length=512)


def key_is_valid(key: str) -> bool:
    return bool(key) and key.isascii() and key.isprintable() and " " not in key


def vault_name(db: Session, owner: int, provider: str) -> str:
    workspace = str(Path(db.get_bind().url.database).resolve()).casefold()
    return f"EduCraft/{sha256(workspace.encode()).hexdigest()[:24]}/{owner}/{provider}"


def winvault():
    if name != "nt":
        raise OSError("Windows Credential Manager is unavailable")
    from ctypes import WinDLL

    dll = WinDLL("advapi32", use_last_error=True)
    dll.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, POINTER(POINTER(Credential))]
    dll.CredReadW.restype = wintypes.BOOL
    dll.CredWriteW.argtypes = [POINTER(Credential), wintypes.DWORD]
    dll.CredWriteW.restype = wintypes.BOOL
    dll.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    dll.CredDeleteW.restype = wintypes.BOOL
    dll.CredFree.argtypes = [wintypes.LPVOID]
    dll.CredFree.restype = None
    return dll


def read_key(target: str) -> str:
    vault = winvault()
    from ctypes import WinError, get_last_error

    retrieved = POINTER(Credential)()
    if not vault.CredReadW(target, CRED_TYPE_GENERIC, 0, byref(retrieved)):
        error = get_last_error()
        if error == ERROR_NOT_FOUND:
            return ""
        raise WinError(error)
    try:
        data = retrieved.contents
        return string_at(data.CredentialBlob, data.CredentialBlobSize).decode("utf-8")
    finally:
        vault.CredFree(retrieved)


def save_key(target: str, key: str) -> None:
    vault = winvault()
    from ctypes import WinError, get_last_error

    material = key.encode()
    buffer = (wintypes.BYTE * len(material)).from_buffer_copy(material)
    record = Credential(Type=CRED_TYPE_GENERIC, TargetName=target, CredentialBlobSize=len(material),
                        CredentialBlob=cast(buffer, POINTER(wintypes.BYTE)), Persist=CRED_PERSIST_LOCAL_MACHINE,
                        UserName="EduCraft")
    try:
        if not vault.CredWriteW(byref(record), 0):
            raise WinError(get_last_error())
    finally:
        for index in range(len(buffer)):
            buffer[index] = 0


def forget_key(target: str) -> None:
    vault = winvault()
    from ctypes import WinError, get_last_error

    if not vault.CredDeleteW(target, CRED_TYPE_GENERIC, 0):
        error = get_last_error()
        if error != ERROR_NOT_FOUND:
            raise WinError(error)


def key_for(db: Session, owner: int, provider: str, supplied: str) -> str:
    if supplied or provider not in ("deepseek", "openai") or name != "nt":
        return supplied
    try:
        return read_key(vault_name(db, owner, provider))
    except (OSError, UnicodeError):
        return ""


@router.get("")
def key_status(owner: Owner, db: DB):
    if name != "nt":
        return {"available": False, "providers": []}
    try:
        providers = [provider for provider in ("deepseek", "openai") if read_key(vault_name(db, owner, provider))]
    except (OSError, UnicodeError):
        return {"available": False, "providers": []}
    return {"available": True, "providers": providers}


@router.put("/{provider}", status_code=204)
def write_key(provider: CloudProvider, data: KeyInput, owner: Owner, db: DB):
    key = data.key.get_secret_value().strip()
    if not key_is_valid(key):
        raise HTTPException(422, "请输入服务商提供的有效 API 密钥。")
    try:
        save_key(vault_name(db, owner, provider), key)
    except OSError:
        raise HTTPException(422, "目前无法使用 Windows 凭据管理器。仍可填写仅用一次的密钥。") from None
    return Response(status_code=204)


@router.delete("/{provider}", status_code=204)
def delete_key(provider: CloudProvider, owner: Owner, db: DB):
    try:
        forget_key(vault_name(db, owner, provider))
    except OSError:
        raise HTTPException(422, "目前无法从 Windows 凭据管理器移除密钥。") from None
    return Response(status_code=204)
