# kaoyan-feeds

「考研外刊」App 的**云端精选源**数据仓库。

GitHub Actions 每天自动抓取各外刊的公开 RSS（BBC / 卫报 / 经济学人 / VOA / The Conversation / 大西洋月刊 / Scientific American 等），
把标题、链接、摘要、RSS 自带正文片段合并成一份 `feeds.json` 提交到本仓库。

App 通过 CDN 读取这份文件：

- 主：`https://raw.githubusercontent.com/guapi0602/kaoyan-feeds/main/feeds.json`
- 备：`https://fastly.jsdelivr.net/gh/guapi0602/kaoyan-feeds@main/feeds.json`

## 说明

- 仓库里只有公开 RSS 的分发数据（标题/链接/摘要），**不含任何个人隐私、代码或密钥**
- 抓取脚本见 `scripts/fetch_feeds.py`，工作流见 `.github/workflows/update.yml`
- 不需要使用时，在仓库 Settings 里 Delete this repository 即可，无任何副作用
