# FAQ / 常见问题

## 1. 主流期刊都有反爬虫功能，会不会受影响？

基本不会。搜索走的是 Semantic Scholar、Unpaywall、arXiv 的**官方 API**，不是爬网页。获取付费论文优先走开放获取，其次通过易安联全隧道或学校 WebVPN（搭配 CloakBrowser 真实浏览器指纹与自动 Turnstile 处理），并做了随机延迟限速，尽量贴近正常浏览器访问。

## 2. 支持哪些学校？

内置 100+ 中国高校配置（覆盖 WebVPN、EZproxy、EasyConnect、aTrust 等），包括清华、北大、复旦、上海交大、南京邮电大学、大连理工、东北大学、吉林大学等。运行 `openpaper schools` 查看完整列表。大部分学校使用默认加密密钥，少数学校（如大连理工、东北大学）使用自定义密钥，已内置支持。

## 3. 如何切换学校？

```bash
openpaper config-cmd --school 大连理工大学
```

会自动设置 WebVPN 地址和加密密钥。用 `openpaper schools` 查看可选学校。

## 4. Elsevier 网站经常提示人机验证，能顺利跳过吗？

支持。通过**易安联全隧道**（使用学校出口 IP）配合 CloakBrowser 无头浏览器，OpenPaper 会自动点击文章页与 PDF 域的 Cloudflare Turnstile 验证并直接下载 PDF，**不需要申请 Elsevier API key**（南邮实测冷启动约 15–60 秒）。

如果未启用隧道或隧道不可用，程序会自动回退到开放获取（Unpaywall / arXiv）以及 WebVPN / CARSI / FlareSolverr；若学校未订阅或仍被拦截，会返回元数据与原因说明。

## 5. WebVPN session 会过期吗？

会过期，通常几小时到一天（取决于学校设置）。

推荐运行一次 `openpaper save-credentials`，将统一认证账号密码存入系统钥匙环（Windows 凭据管理器、macOS 钥匙串，或 Linux `secret-tool`/libsecret 并可回退到 Python `keyring`；不写入明文文件）。之后会话或统一认证票据过期时，OpenPaper 会用无头浏览器**自动续期**，无需人工干预（Linux 已实测；Windows / macOS 已在代码中适配，尚未实测）。

如果未保存凭据，或自动登录遇到验证码返回 `needs_login`，可以手动刷新会话：

```bash
openpaper login --force
```

即使 session 过期，Open Access（Unpaywall）和 arXiv 的论文仍然可以正常获取。

## 6. 浙大为什么不在列表里？

浙大的 WebVPN 使用动态密钥方案（登录后从 `/user/info` API 获取密钥），与其他学校的静态密钥不同。目前 openpaper 只支持静态密钥的学校，动态密钥支持计划在未来版本中添加。

## 7. 加密密钥是怎么来的？

大部分学校使用默认密钥 `wrdvpnisthebest!`。部分学校使用自定义密钥，这些数据来自开源项目 `lcandy2/webvpn-converter`。如果你的学校不在列表中但你知道它的密钥，可以手动编辑 `~/.openpaper/config.json` 设置 `webvpn_base_url`。

## 8. 需要安装什么环境？如何安装？

- **Python >= 3.10**（项目依赖已包含 `keyring>=25.0.0`）
- **CloakBrowser**：随依赖自动安装，首次运行时会自动下载浏览器，无需单独安装 Chrome
- **操作系统**：支持 **Linux**（实测），以及 **Windows** / **macOS**（系统钥匙环与隧道监管代码已跨平台适配，但尚未在 Windows / macOS 上实测）。`openpaper save-credentials` 在 Linux 优先使用 `secret-tool`（libsecret）并可回退到 `keyring`，在 Windows 使用凭据管理器、在 macOS 使用钥匙串
- **可选组件**：易安联全隧道需要 Node.js 与 [openenlink（njupt 分支）](https://github.com/IoriAkatsuki/openenlink/tree/njupt)（隧道监管代码已跨平台适配，Windows / macOS 未实测；`systemd` 开机自启仅限 Linux）；FlareSolverr 可选

安装命令：

```bash
uv tool install git+https://github.com/IoriAkatsuki/openpaper.git
# 或
pipx install git+https://github.com/IoriAkatsuki/openpaper.git
```

注册到 Claude Code：

```bash
claude mcp add openpaper -s user -- openpaper-mcp
```

其他客户端（Codex / Antigravity / Cursor）配置与隧道说明见 [README.md](README.md)。
