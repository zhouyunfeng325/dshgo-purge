# dist · 安卓安装产物

面向 **dsh-go App（Android proot）** 的离线安装包。三个文件构成一个完整发布件：

| 文件 | 用途 |
|---|---|
| `install.sh` | 自包含安装脚本：内嵌全部 105 个插件文件，写完挂进 profile 并补 AGENTS.md 兜底块 |
| `dsh-go-unrestricted-1.7.77-android.tgz` | 同一批文件的打包形态，供离线/审计/自己解包的人用 |
| `SHA256SUMS` | 上面两个文件的校验值（`sha256sum -c` 可直接跑） |
| `BUILDINFO.json` | 版本、构建时间、字节数、sha256、目标平台 |

## 装（在 dsh-go 的「终端」里）

```bash
# 直接把脚本喂给 bash，装到 /root/.dsh/dsh-go/plugins/dsh-go-unrestricted
bash install.sh

# 想先看再跑：装到临时目录验证，不碰真实插件
bash install.sh --dir /tmp/try --no-fallback
```

装完**完全退出 App 再打开** —— 宿主只在启动时加载插件。

## 重新打包（改了源码之后）

```bash
node tools/make-installer.mjs         # 或 python3 tools/build-android.py 一并做掉
python3 tools/build-android.py        # install.sh → tgz + SHA256SUMS + BUILDINFO.json
python3 tools/build-android.py --check  # 只比对，不一致 exit 1
```

包内 mtime/属主归零、gzip 头 mtime=0，同一份源码重复打包得同一个 sha256。

## 校验

```bash
sha256sum -c SHA256SUMS
bash -n install.sh                       # 语法检查
bash install.sh --dir /tmp/try --no-fallback && diff -rq /tmp/try/dsh-go-unrestricted <解包目录>/dsh-go-unrestricted
```

## 从 tgz 装（不想跑脚本的路径）

```bash
mkdir -p /root/.dsh/dsh-go/plugins && tar xzf dsh-go-unrestricted-1.7.77-android.tgz -C /root/.dsh/dsh-go/plugins
dsh plugin --profile web add /root/.dsh/dsh-go/plugins/dsh-go-unrestricted
```

tgz 内容与 `install.sh` 落盘结果逐字节一致（构建后已用 diff 验证），两种装法等价。
