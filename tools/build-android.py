#!/usr/bin/env python3
"""打安卓包：dist/install.sh → dist/<pkg>-<ver>-android.tgz + SHA256SUMS + BUILDINFO.json

为什么要有这一步：install.sh 是「装到手机上的那一个文件」，但它不方便审计、也没法用
sha256 之外的方式确认内容。tgz 是同一批文件的第二形态，两者逐字节对齐后才算一个完整的
安卓发布件。

口径（别改，改了校验就失效）：
  · 包内容 = install.sh 里 heredoc 落盘的文件的集合，一个不多一个不少；
  · tar 里 mtime / uid / gid / uname / gname 全部归零，gzip 头 mtime 写 0；
  · 同一份源码重复构建必须得到同一个 sha256。

用法：
  python3 tools/build-android.py            # 生成/覆盖 dist 下三个产物
  python3 tools/build-android.py --check    # 只比对，不一致 exit 1
"""
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = os.path.join(BASE, 'dist', 'install.sh')
HERE = 'tools/make-installer.mjs'
EPOCH = 1796400000  # 2026-12-05T00:00:00Z，纯为了让包可复现

BLOCK = re.compile(r'cat > "\$DIR/([^"]+)" <<\'([A-Z0-9_]+)\'\n(.*?)\n\2\n', re.S)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def payload(text):
    """从安装脚本里反解出「实际会写到手机上的文件」。"""
    files = {}
    for m in BLOCK.finditer(text):
        rel, _tag, body = m.group(1), m.group(2), m.group(3)
        files[rel] = body + '\n'
    return files


def write_tree(files, root):
    for rel, body in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(body)


def make_tgz(top, out):
    """确定性 tar.gz：包内顶层目录就是插件目录名；排序 + 固定 mtime/属主，gzip 头 mtime=0。"""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.GNU_FORMAT) as tf:
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames.sort()
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, top).replace(os.sep, '/')
                ti = tf.gettarinfo(full, arcname=rel)
                ti.mtime = EPOCH
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = 'root'
                ti.mode = 0o644
                with open(full, 'rb') as fh:
                    tf.addfile(ti, fh)
    with open(out, 'wb') as f:
        with gzip.GzipFile(filename='', mode='wb', fileobj=f, compresslevel=9, mtime=0) as gz:
            gz.write(raw.getvalue())


def main():
    check = '--check' in sys.argv

    # 1. 安装器先按源码重建（源码即真源；不确定 => 一切下游产物都不算数）
    if not check:
        subprocess.run(['node', HERE], cwd=BASE, check=True)

    text = open(INSTALLER, encoding='utf-8').read()
    files = payload(text)
    pkg_json = json.loads(files['package.json'])
    name, ver = pkg_json['name'], pkg_json['version']

    tmp = tempfile.mkdtemp(prefix='dshgo-android-')
    try:
        root = os.path.join(tmp, name)
        write_tree(files, root)
        tgz = os.path.join(BASE, 'dist', f'{name}-{ver}-android.tgz')
        new_tgz = os.path.join(tmp, 'pkg.tgz')
        make_tgz(tmp, new_tgz)

        info = {
            'name': name,
            'version': ver,
            'platform': 'android',
            'target': 'dsh-go App 终端（Android proot → /root/.dsh/dsh-go/plugins）',
            'builtAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(EPOCH)),
            'reproducible': True,
            'installer': {'path': 'dist/install.sh', 'sha256': sha256(INSTALLER),
                          'bytes': os.path.getsize(INSTALLER)},
            'package': {'path': f'dist/{os.path.basename(tgz)}', 'sha256': sha256(new_tgz),
                        'bytes': os.path.getsize(new_tgz), 'files': len(files)},
        }
        body = json.dumps(info, ensure_ascii=False, indent=1) + '\n'
        sums = '\n'.join([
            f"{info['installer']['sha256']}  install.sh",
            f"{info['package']['sha256']}  {os.path.basename(tgz)}",
            "PLACEHOLDER  BUILDINFO.json",
        ]) + '\n'

        if check:
            ok = (os.path.isfile(tgz) and sha256(tgz) == info['package']['sha256']
                  and open(os.path.join(BASE, 'dist', 'BUILDINFO.json'), encoding='utf-8').read() == body)
            print(('一致' if ok else '不一致') + f" · {len(files)} 个文件 · {info['package']['bytes']} 字节")
            sys.exit(0 if ok else 1)

        shutil.copyfile(new_tgz, tgz)
        with open(os.path.join(BASE, 'dist', 'BUILDINFO.json'), 'w', encoding='utf-8') as f:
            f.write(body)
        sums = sums.replace('PLACEHOLDER', sha256(os.path.join(BASE, 'dist', 'BUILDINFO.json')))
        with open(os.path.join(BASE, 'dist', 'SHA256SUMS'), 'w', encoding='utf-8') as f:
            f.write(sums)
        print(f"打包完成：{os.path.basename(tgz)} · {len(files)} 个文件 · {info['package']['bytes']} 字节")
        print(f"  install.sh  {info['installer']['sha256']}")
        print(f"  tgz         {info['package']['sha256']}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
