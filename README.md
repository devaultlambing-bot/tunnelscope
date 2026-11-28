# TunnelScope · 网页卡顿诊断工具

简体中文 · [English](README.en.md)

开了代理的「规则模式」，B 站还是卡。是域名解析慢、连接慢，还是网页迟迟没开始返回内容？TunnelScope 是一个 Python 命令行工具。它对同一个网址测多次，把请求拆成几个阶段，告诉你哪一段明显变慢、哪些请求失败，以及判断依据是什么。

## 快速试跑

电脑上需要有 Python 3.10 或更新版本，以及 curl。在 VS Code 里打开包含本文件的 `TunnelScope` 文件夹，再打开终端运行：

```powershell
python --version
curl.exe --version
python -m tunnelscope --url https://www.bilibili.com/ --samples 5
```

上面用的是 Windows PowerShell。macOS 或 Linux 上用 `curl --version` 检查 curl。如果要测别的网站，就替换 `--url` 后面的地址。

## 开了规则，国内网站还是卡，怎么测？

先在代理客户端里看看是否开启了 **TUN（虚拟网卡）模式**。两种模式的测试方法不同。

### 开了 TUN 模式

先关闭 VPN 或代理，趁网站访问正常时测一轮，保存为基线。基线就是你之后用来对照的「正常速度记录」。

```powershell
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --output reports/baseline.json
```

接着打开 TUN 和规则模式，卡顿出现时，在**同一个 Wi-Fi、同一个网址**下测第二轮：

```powershell
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --baseline reports/baseline.json --output reports/current.json --html reports/current.html
```

### 用的是系统代理或本地代理端口

保持客户端在规则模式。到客户端设置里查 HTTP 或混合代理端口。如果端口是 `7890`，运行：

```powershell
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --proxy http://127.0.0.1:7890 --output reports/current.json --html reports/current.html
```

工具会交替测试「curl 不使用代理」和「curl 把请求交给代理客户端」两种情况。如果客户端提供的是 SOCKS5 端口，用 `socks5h://127.0.0.1:端口号`，域名由 SOCKS 代理侧解析。

## 怎么看报告？

双击 `reports/current.html`。先看两组各成功了几次、总耗时差了多少，再看报告标出的阶段。

| 报告字段 | 怎么理解 |
| --- | --- |
| `dns` / `target_dns` | 把域名查成 IP 花了较久，或 curl 报告目标域名解析失败。 |
| `tcp_connect` | 建立连接较慢或失败。经代理测试时，这段也可能是连接到本地代理。 |
| `tls_handshake` / `tls_certificate` | HTTPS 握手较慢，或 curl 报告证书问题。代理协商也可能计入握手耗时。 |
| `response_wait` | 连接建立之后，等到第一个字节花了较久。请求往返和网站或 CDN 响应都可能影响这段。 |
| `transfer` | 第一个字节到了之后，下载完响应体花了较久。对比时也要看两次返回的内容是否接近。 |
| `proxy_path` | 同一网址经过代理客户端的请求明显更慢。要确认它走了直连还是某个代理节点，可以对照客户端的连接日志。 |

**举个例子。** 假设总耗时中位数从 135 ms 涨到 340 ms，其中首字节等待从 80 ms 涨到 280 ms。工具会标出 `response_wait`，因为这一段多等了 200 ms，解释了大部分增量。本地集成测试用人为延迟验证了这种情况。

如果还想看看电脑到路由器这段是否稳定，运行时可以加上 `--ping-target`，后面填你自己网络的网关 IPv4 地址。报告会显示 Ping 的回复比例和往返耗时中位数。有些设备限制 Ping 回复。

## 测量原理和范围

- 工具从 curl 的累计时间里算出各阶段用时。耗时用成功请求的中位数，失败次数和可判断的阶段也会列出来。
- 单个阶段比基线多至少 50 ms，且达到原来的 1.5 倍时，报告会标记这个阶段。代理组比直连组多至少 150 ms，且达到直连组的 1.8 倍时，会标记 `proxy_path`。这些是诊断阈值，用来找值得关注的差异。
- `direct` 指 curl 绕过应用层代理。系统 VPN 和 TUN 仍可能接管流量。工具测的是单个 HTTP 请求，遇到重定向会记录初始响应。浏览器加载图片、脚本和视频的耗时需要另测。
- 代理侧可能负责解析目标域名，报告里的 `remote_ip` 也可能是代理端地址。实际命中的代理规则以客户端日志为准。
- `reports/` 默认被 Git 忽略。建议用公开网址做作品集示例，避免把含登录参数的网址或私人报告传到 GitHub。

[curl 计时字段](https://curl.se/docs/manpage.html#-w) · [curl 错误码](https://curl.se/libcurl/c/libcurl-errors.html)

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

## 第一次推送到 GitHub

先在 GitHub 创建空仓库 `tunnelscope`。创建时把 README、许可证和 `.gitignore` 留空。然后在 VS Code 中打开解压后的 `TunnelScope` 文件夹，打开终端逐行执行：

```powershell
git --version
git init -b main
git config user.name "你的名字"
git config user.email "你的 GitHub 邮箱或 noreply 邮箱"
git add .
git status
git commit -m "Add TunnelScope network diagnostics"
git remote add origin https://github.com/YOUR-USERNAME/tunnelscope.git
git push -u origin main
```

把示例里的姓名、邮箱和仓库地址换成你自己的。推送时如果弹出 GitHub 登录窗口，按提示登录。通过 `git clone` 下载的项目已有 Git 仓库，可以跳过 `git init`。

`git add` 把改动加入待提交清单，`git commit` 在电脑上保存这个版本，`git push` 把提交发到 GitHub。以后每次改代码，先用 `git status` 查看，再执行 `git add`、`git commit` 和 `git push`。

[GitHub 官方上传教程](https://docs.github.com/zh/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)
