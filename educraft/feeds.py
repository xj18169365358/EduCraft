"""Discover candidate documents from allowlisted official pages and feeds."""

from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException as ProtocolError
import json
from time import monotonic
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4
from xml.etree import ElementTree

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .feed_models import FeedCandidate, KnowledgeFeed
from .knowledge import APPROVED_HOSTS, MAX_DOCUMENT_BYTES, normalized, now
from .knowledge_models import KnowledgeDocument
from .monitor import in_hours
from .net import NoRedirect, https_link


MAX_LIST_BYTES = 1_500_000
MAX_ITEMS = 120


class FeedError(ValueError):
    pass


class Obtained(NamedTuple):
    digest: str
    file_format: str


def official_url(url: str) -> bool:
    if len(url) > 2083 or not https_link(url):
        return False
    parsed = urlsplit(url)
    return parsed.netloc in APPROVED_HOSTS and not parsed.fragment


def fetch(url: str, *, listing: bool):
    if not official_url(url):
        raise FeedError("来源必须使用已支持政府网站的 HTTPS 原始地址。")
    limit = MAX_LIST_BYTES if listing else MAX_DOCUMENT_BYTES
    digest = sha256()
    body = bytearray()
    fetched = 0
    deadline = monotonic() + 22
    request = Request(url, headers={"User-Agent": "EduCraft/0.3 (official document check)"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            if response.status != 200:
                raise FeedError("正式原文暂时无法访问。")
            mime = response.headers.get_content_type()
            encoding = response.headers.get_content_charset() or "utf-8"
            length = response.headers.get("Content-Length")
            first = response.read(8192)
            chunk = first
            while chunk:
                fetched += len(chunk)
                if fetched > limit or monotonic() >= deadline:
                    raise FeedError("来源响应超过本次大小或时间限制。")
                if listing:
                    body.extend(chunk)
                else:
                    digest.update(chunk)
                chunk = response.read(65536)
            if not fetched or (length and int(length) != fetched):
                raise FeedError("来源响应未完整传输。")
    except HTTPError as error:
        with error:
            raise FeedError(f"政府网站返回 HTTP {error.code}。") from None
    except (OSError, ProtocolError, ValueError) as error:
        if isinstance(error, FeedError):
            raise
        raise FeedError("政府网站暂时无法访问。") from None
    if listing:
        return bytes(body), encoding
    if mime == "application/pdf" and first.startswith(b"%PDF-"):
        return Obtained(digest.hexdigest(), "pdf")
    if mime == "text/html":
        return Obtained(digest.hexdigest(), "html")
    raise FeedError("响应不是可识别的 PDF 或网页。")


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = None
        self.label = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.link = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.link:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.link:
            self.links.append((self.link, " ".join(self.label)))
            self.link = None


def discover_items(source_url: str, method: str, keyword: str, body: bytes, encoding: str):
    if method == "rss":
        if b"<!doctype" in body.lower() or b"<!entity" in body.lower():
            raise FeedError("RSS 或 Atom 公告必须为普通 XML。")
        try:
            root = ElementTree.fromstring(body)
        except ElementTree.ParseError as error:
            raise FeedError("原文地址未提供有效的 RSS 或 Atom 公告。") from error
        if root.tag.rsplit("}", 1)[-1] not in ("rss", "RDF", "feed"):
            raise FeedError("原文地址未提供可识别的 RSS 或 Atom 公告。")
        links = []
        for entry in root.iter():
            if entry.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
                continue
            children = {child.tag.rsplit("}", 1)[-1]: child for child in entry}
            tag, title = children.get("link"), children.get("title")
            if tag is not None:
                links.append((tag.attrib.get("href", tag.text or ""), "" if title is None else "".join(title.itertext())))
    elif method == "api":
        try:
            raw = json.loads(body)
            items = raw["items"] if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise TypeError
            links = [(item["url"], item["title"]) for item in items[:250] if isinstance(item, dict)]
            if any(not isinstance(href, str) or not isinstance(label, str) for href, label in links):
                raise TypeError
        except (ValueError, TypeError, KeyError):
            raise FeedError("公告 API 需提供标题 title 和原始地址 url。") from None
    else:
        try:
            parser = LinkParser()
            parser.feed(body.decode(encoding, errors="replace"))
        except (UnicodeError, LookupError) as error:
            raise FeedError("无法识别公告网页编码。") from error
        links = parser.links
    results = {}
    term = normalized(keyword)
    for href, label in links:
        title = " ".join(label.split())[:180]
        try:
            url = urldefrag(urljoin(source_url, href.strip())).url
        except ValueError:
            continue
        if not title or (term and term not in normalized(title)) or url == source_url or not official_url(url):
            continue
        if method == "html" and not urlsplit(url).path.lower().endswith((".pdf", ".html", ".htm")):
            continue
        results.setdefault(url, title)
        if len(results) >= MAX_ITEMS:
            break
    return results


def write_scan(db: Session, feed: KnowledgeFeed, token: str) -> None:
    checked = now()
    try:
        body, encoding = fetch(feed.url, listing=True)
        results = discover_items(feed.url, feed.method, feed.keyword, body, encoding)
        source_ids = {row.url: row.id for row in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.url.in_(results)))}
        added = 0
        for url, title in results.items():
            doc_id = source_ids.get(url)
            statement = insert(FeedCandidate).values(
                id=uuid4().hex, feed_id=feed.id, url=url, title=title, detected_at=checked, document_id=doc_id,
                status="indexed" if doc_id else "detected", note="已关联库中同址资料。" if doc_id else "",
            ).on_conflict_do_nothing(index_elements=["feed_id", "url"])
            added += db.execute(statement).rowcount
        fields = {"status": "checked", "detail": f"找到 {len(results)} 个符合条件的原文链接，新增 {added} 个候选。",
                  "last_success": checked}
    except FeedError as error:
        fields = {"status": "unavailable", "detail": str(error)}
    update_values = {**fields, "last_check": checked}
    db.refresh(feed)
    db.execute(update(KnowledgeFeed).where(KnowledgeFeed.id == feed.id, KnowledgeFeed.next_check == token).values(
        **update_values, next_check=in_hours(min(feed.hours, 6) if fields["status"] == "unavailable" else feed.hours) if feed.hours else None,
    ))
    db.commit()


def scan_feed(db: Session, feed: KnowledgeFeed, *, due: bool = False) -> bool:
    if due and (not feed.hours or not feed.next_check or feed.next_check > now()):
        return False
    if feed.status == "running" and feed.next_check and feed.next_check > now():
        return False
    token = in_hours(0.25)
    claimed = db.execute(update(KnowledgeFeed).where(KnowledgeFeed.id == feed.id, KnowledgeFeed.next_check == feed.next_check,
                                                   KnowledgeFeed.status == feed.status)
                         .values(status="running", next_check=token)).rowcount
    if not claimed:
        return False
    db.commit()
    write_scan(db, feed, token)
    return True


def run_due_feed(engine) -> bool:
    with Session(engine, expire_on_commit=False) as db:
        waiting = db.scalar(select(KnowledgeFeed).where(KnowledgeFeed.next_check <= now(), KnowledgeFeed.hours > 0)
                            .order_by(KnowledgeFeed.next_check).limit(1))
        return scan_feed(db, waiting, due=True) if waiting else False
