# 松下新风 → 小爱音箱（零成本 / 无需 Home Assistant）

让小爱用语音开关新风、调风量。程序常驻运行，不需要 Home Assistant，也不需要公网 IP 或额外硬件。

```
小爱音箱 → 米家 → 巴法云（伪装成一台"风扇"）→ 本程序 → 松下智能家电云 → 35ZDP2C
```

松下这一侧走的是「松下智能家电」App 同一个云账号的官方接口；协议字段表来自社区开源项目 `dkong5ssss/panasonic_smart_china_erv`（MIT，见 `LICENSE-UPSTREAM`），网络层用标准库重写，**零 pip 依赖**。

---

## 适合谁

家里是**中国大陆版「松下智能家电」App 绑定的新风**（含 35ZDP2C），想用小爱音箱语音控制，但：

- 不想买 Home Assistant 网关 / 不想折腾 Home Assistant
- 没有公网 IP、不想做内网穿透
- 不想换掉原来的面板或 App

如果你的新风接的是海外 Comfort Cloud，这个项目不适用。

---

## 一、准备（约 5 分钟）

### 1. 巴法云

1. 注册并登录 <https://cloud.bemfa.com>。
2. 控制台左侧复制**私钥 UID**。
3. 在控制台创建主题，**必须以 `003` 结尾**，例如 `xinfeng003`。米家据此把它识别成「风扇」。
   - 只有 `003` 风扇支持小爱的档位指令（「调到一档/二档/三档/四档」，下发 `on#1`~`on#4`）。
   - ⚠️ **不要用 `023` 新风机模型（`ventilator`）**。它能同步进米家，但米家/小爱的语音能力集里没有这个品类的档位控制，说「调到二档」会回「暂不支持这个操作」——实测日志里根本收不到下发指令，跟脚本无关。
   - TCP 创客云控制台：<https://cloud.bemfa.com/tcp/index.html>
   - 主题名只能用字母/数字/下划线，中文只能作为**昵称**；小爱喊的是昵称，建议设成「新风机」。

### 2. 米家 / 小爱

1. 米家 App → 我的 → 添加其他平台设备 → 添加 → 找到「巴法」→ 用巴法账号登录。
2. 点「同步设备」。新设备位于**其他平台设备 → 巴法**里，不在首页，这是正常的。
3. 看一眼设备名。巴法云的**主题昵称**会作为米家里的设备名；若显示成一串英文（如 `xinfeng003`）或「风扇」，就在米家 App 里把它重命名为「新风机」——小爱只认米家里的名字。
4. 确保小爱音箱和米家是同一账号。

> ⚠️ **删掉旧主题、重新建主题之后，米家不会自动替换设备**。旧设备会残留在列表里、显示为不可操作，小爱就会回「没有发现可操作的新风机」。此时必须去「其他平台设备 → 巴法」取消绑定，再重新添加一次巴法账号，让设备列表整个刷新。

### 3. Python

需要 Python 3.9 或更高版本（macOS / Linux / Windows 均可）。无需安装任何第三方包。

---

## 二、运行

克隆本仓库后，在本目录执行：

```bash
# 1. 交互式配置：输入松下账号密码 + 巴法 UID/主题，自动发现设备并探测协议
python3 bridge.py --setup

# 2. 先检查一遍（不启动服务，只读状态）
python3 bridge.py --check

# 3. 常驻运行
python3 bridge.py
```

不想用向导的话，也可以手动 `cp config.example.json config.json` 再按下面的配置说明填写。

macOS 也可以直接双击 `start.command`。如果从 GitHub 下载的压缩包丢了执行权限，先跑一次 `chmod +x start.command`。

`config.json` 含账号密码，程序会自动设为 600 权限，**不要提交到 Git、不要发给别人**。仓库里只有脱敏的 `config.example.json`。

启动后本机可打开状态页：<http://127.0.0.1:8765>。页面能看当前状态、运行日志，也能点按钮测试开关/档位。

### 开机自启（macOS，可选）

`python3 bridge.py` 关掉终端就停了。想开机自动跑，用 LaunchAgent。

仓库里带了 `enable-autostart.command`：双击它，会依次停掉正在跑的手动实例、把服务注册给 launchd、再验证状态页。首次使用先确认脚本里的 `LABEL` 和 plist 路径跟你本机一致——换机器或改了目录就得跟着改。它会在没有配置时自动生成 plist，所以新机器直接双击即可。从 GitHub 下载后如果丢了执行权限，先 `chmod +x enable-autostart.command`。

想手动配置的话，新建 `~/Library/LaunchAgents/com.xiaomi.erv.bridge.plist`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.xiaomi.erv.bridge</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>/换成你的路径/xiaoai-erv-bridge/bridge.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/换成你的路径/xiaoai-erv-bridge</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>10</integer>
    <key>Umask</key>
    <integer>63</integer>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
    </dict>
    <key>StandardOutPath</key>
    <string>/换成你的路径/xiaoai-erv-bridge/launchd.out.log</string>
    <key>StandardErrorPath</key>
    <string>/换成你的路径/xiaoai-erv-bridge/launchd.err.log</string>
</dict>
</plist>
```

然后加载并确认：

```bash
plutil -lint ~/Library/LaunchAgents/com.xiaomi.erv.bridge.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.xiaomi.erv.bridge.plist
launchctl list | grep xiaomi.erv        # 第二列是 PID 就说明在跑
```

几个要点：

- `KeepAlive` 让进程挂掉后自动重启，`ThrottleInterval` 防止配置填错时疯狂重试。
- `WorkingDirectory` 必须设，程序按相对路径读 `config.json`。
- 用绝对路径的 `/usr/bin/python3`，launchd 环境里没有你 shell 的 PATH。
- 临时停掉：`launchctl bootout gui/$(id -u)/com.xiaomi.erv.bridge`；恢复：把 `bootstrap` 再跑一次。
- 改了代码或配置，得先 `bootout` 再 `bootstrap`，否则跑的还是旧进程。

> 如果你在 WorkBuddy 这类沙箱环境里让 AI 帮你配，`launchctl bootstrap` 会报 `Input/output error`——沙箱没有注册 launchd 服务的权限，必须自己在终端里跑一次。

---

## 三、对小爱说的话

| 语音 | 实际动作 |
| --- | --- |
| 小爱同学，打开风扇 | 开机，保持原风量 |
| 小爱同学，关闭风扇 | 关机 |
| 小爱同学，风扇调到一档 | 静音 |
| 小爱同学，风扇调到二档 | 低风量 |
| 小爱同学，风扇调到三档 | 高风量 |
| 小爱同学，风扇开了吗 | 回答开/关（程序每 30 秒上报状态） |

> **为什么只能喊「风扇」**：主题必须是 `003` 风扇类型，小爱才认得档位指令；`023` 新风机模型不在巴法官方小爱支持的 7 类主题后缀（001/002/003/004/005/006/009）里，米家会直接回「暂不支持这个操作」。而米家的第三方平台设备没有改名入口，设备名只能来自巴法云上游，小爱对 `003` 这类设备默认按品类词「风扇」识别——昵称改成「新风机」也压不住品类词。想让它听懂「新风」，用**小爱训练**做一层别名，两种做法任选：
>
> - 小爱音箱 App → 技能中心 → 小爱训练 → 创建训练：「用户说」填「打开新风」，「小爱执行」选「设备控制」→ 那台风扇 → 打开。关闭、一档、二档、三档各建一条。
> - 米家 App → 智能 → 右上角 ＋ → 手动控制：命名「打开新风」，执行动作选小爱音箱 → 自定义指令 → 填「打开风扇」→ 静默执行。
>
> 训练是精确匹配，要按建好的说法念，「新风开小一点」这类变体不认。原来的「打开风扇」仍然可用，两种叫法并存。

**档位映射**（35ZDP2C 通常识别为 LD6C，风量值是 0=静音 / 1=低 / 2=高）：

| 小爱档位 | 松下风量 |
| --- | --- |
| 一档 | 0 静音 |
| 二档 | 1 低 |
| 三档 | 2 高 |
| 四档 | 2 高 |

如果你觉得"一档应该是低风而不是静音"，可以在 `config.json` 的 `options.speed_on_voice` 里覆盖，例如：

```json
"speed_on_voice": {"1": 1, "2": 2, "3": 2, "4": 2}
```

程序会用这个映射把小爱的 1~4 档直接翻译成松下的风量值。

---

## 四、配置说明

```json
{
  "panasonic": {
    "username": "松下智能家电账号",
    "password": "密码",
    "model_hint": "35ZDP2C",
    "device_id": "自动发现后填入",
    "device_name": "设备名",
    "device_subtype": "云端返回的 devSubTypeId",
    "resolved_token": "自动生成的设备 token",
    "protocol": "AUTO"
  },
  "bemfa": {"uid": "巴法私钥", "topic": "xinfeng003"},
  "options": {
    "poll_interval": 30,
    "command_delay": 2,
    "speed_on_voice": {},
    "relogin_hours": 0,
    "web_port": 8765,
    "log_level": "INFO",
    "log_file": "bridge.log"
  }
}
```

- `protocol`：`AUTO` 会登录时自动探测；若探测不准，可手动写 `LD6C`、`MIDERV`、`SMALLERV`、`DCERV`、`LD5C` 等再重启。
- `poll_interval`：状态轮询间隔（秒）。太小容易和手机 App 抢会话，默认 30 秒。
- `command_delay`：下发指令后等待多少秒再回读状态，默认 2 秒。
- `relogin_hours`：定时重登松下账号的小时数，`0` 表示只在被踢下线时重登。松下是单会话，手机 App 重新登录可能把程序踢掉，程序会自动恢复。
- `web_port`：设为 `0` 可关闭本地状态页。

---

## 五、排障

| 现象 | 排查 |
| --- | --- |
| 米家/小爱看不到设备 | 主题名是否以 `003` 结尾；米家是否点了「同步设备」；是否绑定了同一个巴法账号；设备只出现在「其他平台设备 → 巴法」 |
| 小爱回「暂不支持这个操作」 | 主题误用了 `023` 新风机模型；改成 `003` 风扇主题，并在米家重新「同步设备」 |
| 小爱回「没有发现可操作的 XXX」 | 米家里留着已被删掉的旧设备，或新设备没同步进来。到「其他平台设备 → 巴法」取消绑定后重新添加；也可先喊「风扇调到二档」按类型词验证设备到底有没有同步成功 |
| 小爱喊了没反应 | 看状态页日志有没有「收到小爱指令」；巴法云控制台该主题是否显示设备在线 |
| 收到指令但机器不动 | 看日志里的「执行控制」和错误；运行 `python3 bridge.py --check`；如协议探测错，手动指定 `protocol` |
| 状态一直是旧的 | 松下云状态有缓存；`command_delay` 可调大；手机 App 正在操作会抢占会话 |
| 登录失败 / 会话失效 | 密码是否正确；手机 App 是否刚重新登录；程序会在下一次请求自动重登 |
| 松下返回 `4139 密码错误次数超过限制` | 连续输错密码触发云端锁定，需在松下 App 用短信验证码登录/重置密码，或等锁定解除后再试；不要在程序里反复重试 |
| 想用 Home Assistant | 可在 HA 装 HACS 集成 `Panasonic Smart China ERV`，再用巴法云插件或小米中枢网关虚拟事件接小爱；本程序是不依赖 HA 的轻量替代方案 |

---

## 六、文件

| 文件 | 作用 |
| --- | --- |
| `bridge.py` | 主程序：配置向导、控制映射、轮询、状态页 |
| `panasonic_client.py` | 松下云登录、设备发现、协议探测、读写控制 |
| `bemfa_client.py` | 巴法云 TCP 订阅/上报（含心跳与自动重连） |
| `panasonic_const.py` | 上游 MIT 项目的协议字段表（原始拷贝） |
| `config.example.json` | 配置模板 |
| `start.command` | macOS 双击启动 |
| `LICENSE-UPSTREAM` | 上游协议表许可证 |

本项目为非官方个人工具，与松下、小米、巴法云无隶属关系。云端指令依赖外网，断网时不可用；家里面板仍可正常控制。
