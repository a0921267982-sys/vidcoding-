# AI Traffic Light · Claude Code / Codex 桌面信号灯

<p align="center">
  <strong>Sci-fi HUD desktop status light for Claude Code & Codex — 余光一扫,就知道 AI 在干嘛。</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.7+-blue" alt="Python 3.7+">
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-lightgrey" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/deps-Pillow-brightgreen" alt="Pillow">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
</p>

---

## 长这样 · What it looks like

赛博 HUD 面板:青色边角括号 + 会话来源表头(CLAUDE / CODEX)+ 三颗立体玻璃灯珠 + 中英双语状态。

|         灯         | 状态              | 触发                        |
| :-----------------: | :---------------- | :-------------------------- |
| 🔴 等待确认 CONFIRM | AI 在等你授权     | Claude/Codex 弹出权限确认框 |
|  🟡 运行中 RUNNING  | AI 正在干活       | 提交任务后、工具执行中      |
|   🟢 已完成 DONE   | 刚刚干完(闪 6 秒) | 回合结束                    |
|       (隐藏)       | 空闲              | 无活跃会话时窗口自动消失    |

**多窗口聚合为一盏灯**,优先级:红 > 绿(闪现)> 黄。任何一个窗口需要授权都会亮红;任何一个窗口结束都会闪绿。标签显示活跃会话数(如 `运行中 ·2`)。左键拖动,右键退出。

## 原理 · How it works

```
Claude Code hooks ──┐                        ┌─ traffic_light.py (tkinter+Pillow)
                    ├─► traffic-update.ps1 ──►  ~/.claude/traffic_status/<session_id>.json
Codex hooks ────────┘    (读 stdin session_id)   widget 每 0.5s 聚合全部槽位
```

- 会话身份 = hook stdin JSON 里的 `session_id`(**不要用进程树找 PID**——Claude 会 spawn 大量短命 claude.exe,PID 方案闪烁+虚高)。
- 槽位陈旧治理:running/confirm 超 180s 未刷新不再点灯;finished 显示 6s 后清除;进程死亡即删槽。
- 排查日志:`~/.claude/traffic_status/events.log`(时间 / app / 状态 / 事件名 / 会话)。

## 安装 · Quick Start

前提:Windows 10/11,Python 3.7+(含 tkinter 和 Pillow:`pip install pillow`)。

**① 启动灯**:双击 `start_traffic_light.cmd`(空闲时隐藏是正常的,有活动才出现)。

**② Claude Code 接入**:运行 `setup_hooks.cmd`,按提示把生成的 hooks 合并进 `%USERPROFILE%\.claude\settings.json`,然后**重启所有 Claude 会话**(hooks 不热加载,改完必须重启)。

**③ Codex 接入(可选)**:

1. `%USERPROFILE%\.codex\config.toml` 加:`[features]` 下 `hooks = true`
2. 把 `codex\hooks.json` 复制到 `%USERPROFILE%\.codex\hooks.json`(如用户目录不同,改里面 ps1 路径)
3. **信任(必须)**:终端运行 codex(VS Code 插件用户:插件目录里 `...\bin\windows-x86_64\codex.exe`),输 `/hooks` → 全部 Trust → 退出。未信任的 hooks 会被**静默跳过**,这是最常见的"Codex 不亮灯"原因。hooks.json 内容一改就要重新信任。
4. 重载 VS Code 窗口。

## 关键事件映射(踩坑结晶)

| 事件                        | → 状态 | 说明                                                                                                                                                 |
| :-------------------------- | :------ | :--------------------------------------------------------------------------------------------------------------------------------------------------- |
| UserPromptSubmit            | 黄      | 提交任务                                                                                                                                             |
| **PermissionRequest** | 红      | **VS Code 里必须用它**——`Notification` 在 VS Code 扩展中永远不触发(官方缺口 anthropics/claude-code#59718),仅终端 CLI 有效(两个都配,全覆盖) |
| PreToolUse                  | 黄      | 关键防误报:PermissionRequest 连自动批准的调用也触发,授权通过后 PreToolUse 立即把红盖回黄;真等授权时无此事件,红灯保持                                 |
| PostToolUse                 | 黄      | 工具结束                                                                                                                                             |
| Stop                        | 绿      | 回合结束                                                                                                                                             |

Codex 同样支持 UserPromptSubmit / PermissionRequest / PreToolUse / Stop。

## 自定义 · Customization

`traffic_light.py` 顶部:`W,H`(面板尺寸)、`BULB_D`(灯珠直径)、`COLOR`(配色)、`FINISHED_TTL`(绿灯时长)、`ACTIVE_TTL`(陈旧判定)、`RED_DELAY`(红灯防抖)、`POLL_MS`(刷新)。

## 故障排查 · Troubleshooting

- **灯全程不动** → 会话是在装 hooks 前开的:重启会话(不热加载)。
- **不弹授权框就没红灯** → 语义正确:自动批准的命令不请求授权。
- **Codex 不亮** → 没做信任,见上文③;`codex doctor` 查配置。
- **events.log 不更新但灯正常** → 有进程(如 `tail -f`)锁了日志;杀掉即可,槽位写入不受影响。
- 手动测试:`echo {"session_id":"t1"} | powershell -File %USERPROFILE%\.claude\hooks\traffic-update.ps1 -Status running -App claude`

## Files

| 文件                                 | 用途                                   |
| :----------------------------------- | :------------------------------------- |
| `traffic_light.py`                 | HUD 灯面板(tkinter + Pillow 渲染)      |
| `start_traffic_light.cmd`          | 一键启动                               |
| `setup_hooks.cmd`                  | 安装向导(装 ps1 + 生成本机 hooks 配置) |
| `.claude/settings.json`            | Claude hooks 配置(参考/待合并)         |
| `.claude/hooks/traffic-update.ps1` | 核心:hook → 会话槽位 JSON             |
| `codex/hooks.json`                 | Codex hooks 配置样例                   |

## License

MIT — see [LICENSE](./LICENSE).
