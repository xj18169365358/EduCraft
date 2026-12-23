"""Public lesson reports. Only bibliographic facts and links are distributed."""

from typing import NamedTuple


class LessonReport(NamedTuple):
    title: str
    date: str
    teachers: str
    topics: str
    url: str
    sha256: str


REPORTS = {
    "第一课": LessonReport(
        "中国空间站首次太空授课活动取得圆满成功", "2021-12-09", "翟志刚、王亚平、叶光富",
        "微重力、细胞学实验、人体运动、液体表面张力",
        "https://www.cmse.gov.cn/kpjy/tgkt/gftg/202112/t20211209_49179.html",
        "a05597130a88873e3553a04e66e068fdde29520706e0b5d5b16b59219f72b66c",
    ),
    "第二课": LessonReport(
        "中国空间站第二次太空授课活动取得圆满成功", "2022-03-23", "翟志刚、王亚平、叶光富",
        "微重力、太空冰雪、液桥、水油分离、太空抛物",
        "https://www.cmse.gov.cn/xwzx/zhxw/202203/t20220323_49430.html",
        "7539c5fd0646af96089c94cb2aab1fbed508f6f324649ed7aab53ae9ac1e043e",
    ),
    "第三课": LessonReport(
        "中国空间站第三次太空授课活动取得圆满成功", "2022-10-12", "陈冬、刘洋、蔡旭哲",
        "微重力、毛细效应、水球、太空饮水、扳手、水稻、拟南芥",
        "https://www.cmse.gov.cn/xwzx/202210/t20221013_51024.html",
        "24f60f1e3c2c0fcea1311ad996d46b9501f77dd6d648074d47dc23d842caa68b",
    ),
    "第四课": LessonReport(
        "中国空间站第四次太空授课活动取得圆满成功", "2023-09-21", "景海鹏、朱杨柱、桂海潮",
        "梦天实验舱、球形火焰、乒乓球、动量守恒、陀螺",
        "https://www.cmse.gov.cn/xwzx/202309/t20230921_54347.html",
        "aeb0e0575c42eef3317dcdf6db866626c22b98c410e95fcd46821335d0f30022",
    ),
}
