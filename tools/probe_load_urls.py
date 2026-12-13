r"""探测可用于缓冲膨胀测试的下载源（一次性调研脚本）。

缓冲膨胀测试必须真实产生下载流量，否则测出的"A 级"是假结论——
没有负载就测不出队列积压。本脚本逐个验证候选 URL 是否真能持续下载。
"""
from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request

CANDIDATES = [
    # 国内云厂商镜像的 Ubuntu 24.04 LTS 索引包。
    # 为什么不再用 24.04.1 的 ISO 路径：发行点更新会把旧 ISO 从 Releases
    # 目录撤下（实测返回 404），而 dists/noble 的 Packages.gz 随 LTS 周期
    # 长期有效；单个约 20MB，持续读取足够制造排队。
    "https://mirrors.huaweicloud.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://mirrors.tuna.tsinghua.edu.cn/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://mirrors.aliyun.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    "https://mirrors.cloud.tencent.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz",
    # 微信安装包 CDN（参考项目也用这个，证书链为 DigiCert）
    "https://dldir1.qq.com/weixin/Windows/WeChatSetup.exe",
    # 跨境测速文件。LanPulse 严格要求 HTTPS，不再保留明文 HTTP 回退：
    # 明文通道允许中间人改写内容，测出来的延迟不代表真实链路。
    "https://speed.cloudflare.com/__down?bytes=10000000",
]

MAX_SECONDS = 4.0
CHUNK = 65536


def probe(url: str) -> tuple[bool, int, float, str]:
    """返回 (可用, 读取字节数, 耗时秒, 说明)。"""
    start = time.perf_counter()
    read = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "LanPulse/1.1"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            while time.perf_counter() - start < MAX_SECONDS:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                read += len(chunk)
                if read >= 3 * 1024 * 1024:
                    break
        elapsed = time.perf_counter() - start
        ok = read >= 512 * 1024        # 至少读到 512KB 才算"真能跑负载"
        return ok, read, elapsed, ""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return False, read, time.perf_counter() - start, f"{type(exc).__name__}: {str(exc)[:70]}"


def main() -> int:
    print("探测缓冲膨胀测试的可用下载源：\n")
    good: list[tuple[str, float]] = []
    for url in CANDIDATES:
        ok, read, secs, err = probe(url)
        mb = read / 1024 / 1024
        speed = mb / secs if secs > 0 else 0
        mark = "OK  " if ok else "FAIL"
        print(f"[{mark}] {url[:72]}")
        if ok:
            print(f"       {mb:.2f} MB / {secs:.1f}s = {speed:.1f} MB/s")
            good.append((url, speed))
        else:
            print(f"       {mb:.2f} MB，{err}")

    print()
    if good:
        good.sort(key=lambda x: -x[1])
        print("推荐（按速度排序）：")
        for url, speed in good:
            print(f"  {speed:5.1f} MB/s  {url}")
        print("\n建议把最快的两个写进 LOAD_URLS / CN_LOAD_URLS（全部使用 https://）")
    else:
        print("没有可用的负载源。缓冲膨胀测试应改为 SKIP，而不是给出虚假的 A 级。")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
