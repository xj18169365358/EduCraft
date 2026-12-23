# 内置教育数据

内置数据在 `educraft/data/official_knowledge.json`，共八份文件。每份记录包含发布机构、版本、官方 URL、SHA-256 指纹和所录短摘录。五份 PDF 的扫描摘录逐页与原图对照，政策摘录按官方网页正文校对。

- 义务教育课程方案、语文、数学、英语、科学课标及发布通知。[教育部发布通知及附件](https://www.gov.cn/zhengce/zhengceku/2022-04/21/content_5686535.htm)
- 国家“双减”意见。条款入口保留正式文件正文锚点和查找短语。[中国政府网原文](https://www.gov.cn/zhengce/2021-07/24/content_5627132.htm)
- 北京市义务教育课程实施办法印发通知。地方适用范围、页上效力记录和人工复核分别保存。[北京市政府原文](https://www.beijing.gov.cn/zhengce/gfxwj/202209/t20220908_2811104.html)

教材目录可用来核对书目，教材全文、完整教学视频及第三方作品需要独立授权后处理。发现勘误时请报告官方链接、版本、准确页码和对照文字。

## 学业质量与评价建议

2026 年 12 月 23 日重新取得四份中国政府网课标 PDF，文件 SHA-256 均与首批记录相同。对照扫描原页核查章节、文字和印刷页。下表列出 `educraft/data/quality_knowledge.json` 中的 12 条短摘录，数字依次为 PDF 页和印刷页。检索关键词和教师的关联理由不属于课标原文。

| 课标 | 学业质量描述 | 评价建议 |
| --- | --- | --- |
| 语文 | [46 / 39](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625852228892.pdf#page=46) 第二学段，诵读与理解 | [53 / 46](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625852228892.pdf#page=53) 过程性评价、[54 / 47](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625852228892.pdf#page=54) 及时改进 |
| 数学 | [90 / 83](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625858986255.pdf#page=90) 第四学段，解释结果、方法多样性 | [96 / 89](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625858986255.pdf#page=96) 评价方式 |
| 英语 | [51 / 44](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625865933831.pdf#page=51) 表 23 第 2-3、2-8 项 | [60 / 53](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625865933831.pdf#page=60) 评价目标和方式 |
| 科学 | [121 / 114](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625878910829.pdf#page=121) 三至四年级控制变量、[122 / 115](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625878910829.pdf#page=122) 五至六年级改进模型 | [127 / 120](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625878910829.pdf#page=127) 综合评价 |

课标适用范围按正文所列年级登记，其他学制需对照当地实施要求。这里只核对 2022 年版原页，后续修订与教材版次另行核查。

## 其他来源与核验范围

**按政策发布日期检索** 采用原页的公布时间。2026 年 12 月 23 日复核中国政府网“双减”意见发布日期为 2021 年 7 月 24 日。[教育部课标印发通知](https://www.moe.gov.cn/srcsite/A26/s8001/202204/t20220420_619921.html) 于 2022 年 4 月 21 日发布，3 月 25 日为成文日期。课标附件展示随通知公开的日期，后续修订另见版次说明。北京文件沿用 2026 年 12 月 14 日核对的 2022 年 9 月 7 日发布日期，12 月 23 日脚本访问收到 HTTP 403。新登记政策须在元数据核对后提供完整的 YYYY-MM-DD 日期才能参加日期筛选。筛选不会改变政策效力。

**科学公开课目录** 2026 年 12 月 23 日对照[天宫课堂专题](https://www.cmse.gov.cn/kpjy/tgkt/)所链接的[第一课](https://www.cmse.gov.cn/kpjy/tgkt/gftg/202112/t20211209_49179.html)、[第二课](https://www.cmse.gov.cn/xwzx/zhxw/202203/t20220323_49430.html)、[第三课](https://www.cmse.gov.cn/xwzx/202210/t20221013_51024.html)、[第四课](https://www.cmse.gov.cn/xwzx/202309/t20230921_54347.html)官方报道，逐项核对活动名称、授课人、发布日期和主题。第三课原页标明 2022 年 10 月 12 日。目录保留网址和原网页指纹，不提供影像或正文再分发。使用影像前需核对[官方版权说明](https://www.cmse.gov.cn/dmt/bqsm/)。备课适用范围为项目建议，报道未指定教材版次。实际学习效果尚未评估。

**导入报告书目** 根据阶段 0 已核对的目录和 DOI 登记人民教育出版社四年级语文上、下册的两条目录，以及 Black、Wiliam 的 *Assessment and Classroom Learning*（1998）。教材实际印次、论文方法及结论均需进一步核对。种子记录只含书目信息和来源网址。[电子教材目录](https://basic.smartedu.cn/tchMaterial) · [原始 DOI](https://doi.org/10.1080/0969595980050102)

**地理扩展课标** 单独导入。在 2026 年 12 月 21 日对照中国政府网 PDF 第 11 页、印刷第 4 页，核对课程目标、人地协调观和综合思维三条短摘录。[地理课标原页](https://www.gov.cn/zhengce/zhengceku/2022-04/21/P020231110625877186721.pdf#page=11)

**课堂反馈研究** 单独导入。Wisniewski、Zierer 和 Hattie 于 2020 年发表的元分析提供关于反馈内容和反馈形式的两条原文摘录。2026 年 12 月 22 日对照 Frontiers PDF 第 1 页核对文字、作者与 DOI，对照第 14 页及出版方网页核对许可。条目属于学术研究，引用时应说明方法局限及本班适用条件。[论文原页](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.03087/pdf#page=1) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
