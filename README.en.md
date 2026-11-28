# TunnelScope

[简体中文](README.md) · English

A Python CLI that measures where a web request slows down when a VPN or proxy is enabled. It reports DNS lookup, TCP connection, TLS setup, first-byte wait, and response transfer times, plus a likely phase for common request failures.

## Quick start

Install Python 3.10 or newer and make sure `curl --version` works. Open a terminal in the project directory.

```sh
python -m tunnelscope --url https://example.com --samples 5
```

## Diagnose a slow website while using a VPN

Replace `https://www.bilibili.com/` with the exact public URL you want to test. Use the same URL and network for both runs.

**1. While the site is working well**, save a baseline. For a VPN comparison, turn the VPN off first.

```sh
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --output reports/baseline.json
```

**2. With VPN or rule mode on**, reproduce the slowdown and run the same test again.

If your client uses system VPN or TUN mode, compare the current request with the saved baseline.

```sh
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --baseline reports/baseline.json --output reports/current.json --html reports/current.html
```

If your client uses a local HTTP or SOCKS proxy, compare direct requests with requests sent through the client's listening port. Replace `7890` with the actual port.

```sh
python -m tunnelscope --url https://www.bilibili.com/ --samples 5 --proxy http://127.0.0.1:7890 --output reports/current.json --html reports/current.html
```

Open `reports/current.html` in a browser. For an optional ICMP measurement, add `--ping-target` followed by the IPv4 address of your actual gateway. The report shows the observed reply rate and median round-trip time.

### Read the result

| Finding | What the measurement supports |
| --- | --- |
| `dns` or `target_dns` | The lookup was slow or curl reported a target name lookup failure. |
| `tcp_connect` | Connection setup was slow or curl could not establish the TCP connection. In proxy mode this can be the connection to the proxy. |
| `tls_handshake` or `tls_certificate` | curl spent time setting up TLS or reported a handshake/certificate error. Proxy negotiation can contribute to elapsed setup time. |
| `response_wait` | More time elapsed before the first byte. This includes network transit as well as time spent by the site or CDN. |
| `transfer` | Downloading the response body took longer. Check whether the two runs received comparable responses. |
| `proxy_path` | The explicit proxy run was slower than the direct run for the same URL. The client can still apply its own routing policy. |

For example, if total median time rises from 135 ms to 340 ms and first-byte wait rises from 80 ms to 280 ms, TunnelScope flags `response_wait` as the largest observed stage increase. Those numbers are illustrative. The test suite verifies this behavior against a local HTTP server with a controlled delay.

## Measurement details

- curl reports cumulative timings. TunnelScope subtracts the earlier milestones and takes the median of successful requests. It also reports the count and stage of failures, so partial outages are visible.
- The baseline comparison shows total change and flags a stage when it increases by at least 50 ms and reaches at least 1.5× its baseline. Direct/proxy mode interleaves requests and reports a proxy slowdown at 150 ms and 1.8× the direct median. These thresholds are heuristics.
- `direct` bypasses curl's explicit and environment-configured proxies. System VPN/TUN routing still applies. A browser using the system HTTP proxy can take a different path, so use `--proxy` to exercise the client in that setup.
- The tool measures one HTTP request per sample. It records the initial redirect response and excludes other browser requests such as scripts and images. A VPN routing rule, upstream hop, or specific CDN server can require additional evidence.
- A proxy can resolve the target name remotely and `remote_ip` can show the proxy peer. ICMP may be filtered. Keep private URLs and reports out of public commits. The default `reports/` directory is ignored by Git.

[curl timing fields](https://curl.se/docs/manpage.html#-w) · [curl error codes](https://curl.se/libcurl/c/libcurl-errors.html)

## Run tests

```sh
python -m unittest discover -s tests -v
```

## First GitHub push

Create an empty repository on GitHub named `tunnelscope`. Leave README, license and .gitignore unselected when creating it. If you downloaded and extracted the source ZIP, open the project folder in VS Code, start a terminal there, and run:

```sh
git --version
git init -b main
git config user.name "Your Name"
git config user.email "Your GitHub account email or GitHub noreply address"
git add .
git status
git commit -m "Add TunnelScope network diagnostics"
git remote add origin https://github.com/YOUR-USERNAME/tunnelscope.git
git push -u origin main
```

Replace the name, email, and remote URL before running their respective commands. Complete GitHub sign-in if prompted. If you cloned an existing repository, Git is already initialized.

`git add` stages the files, `git commit` saves a local version, and `git push` sends it to GitHub. For later edits, run `git status`, `git add`, `git commit`, and `git push`.

[GitHub guide for uploading local code](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)
