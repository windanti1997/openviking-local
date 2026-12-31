"""Patch only the two known Studio 0.6.0 bundles in this instance's venv."""
import hashlib
import sys
import sysconfig
from pathlib import Path

assets = Path(sysconfig.get_path("purelib")) / "openviking/web_studio/dist/assets"


def patch(name, digest, old, new, count):
    target = assets / name
    if not target.exists():
        print("Studio 补丁跳过：", name)
        return
    raw = target.read_bytes()
    if raw.count(new.encode()) == count:
        return
    if hashlib.sha256(raw).hexdigest() != digest or raw.count(old.encode()) != count:
        print("Studio 文件版本不同，保留原文件：", name)
        return
    # uv can hard-link cached files. Never modify a shared inode in place.
    temp = target.with_suffix(".patched")
    with temp.open("xb") as f:
        f.write(raw.replace(old.encode(), new.encode()))
    temp.replace(target)


if __name__ == "__main__":
    if not (Path(sys.prefix).parent / ".ov-local-v1").is_file():
        raise SystemExit("仅适用于 deploy.py 创建的专用环境。")
    patch("thread-B4r1Yz1I.js", "86231ef6a0b9347e344837618a9c36099578c6c4acf3aee66ab1e18f49fa5900",
          "include_tags:we(t)?void 0:!0",
          r"include_tags:we(t)||/^viking:\/\/buckets(?:\/|$)/i.test(t)?void 0:!0", 2)
    signature = "async function dy(e,n,t){"
    patch("route-Ci2eZ1iR.js", "47f50c9c1898e2ff750866505fddfbc6f7970728ca706cc11f309efd0b02676e",
          signature, signature + r'''if(/^viking:\/\/buckets(?:\/|$)/i.test(n)){const page=await e.requestEnvelope({method:"GET",path:re.fsLs,query:{uri:n,output:"original",node_limit:200},options:t});const rows=page.result.map(item=>item.uri);return{abstract:[n,...rows].join("\n\n"),overview:JSON.stringify({uri:n,children:rows,has_more:page.has_more},null,2)}}''', 1)
