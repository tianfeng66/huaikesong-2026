# 接力卡：技术报告幻灯片 + 演示视频（2026-11-16 约 11:00 存档）

> 给下一个会话用。读完这一页就能接着改，不用翻聊天记录。评审 13:00 开始，我们第 3 个上场。

## 现在的状态

- **幻灯片**：`src/ui/slides.html`，一个文件三套叙事，每套 8 页。算力机上访问 `/slides`（默认故事版），`?v=story|pitch|paper` 切换，`#3` 直接跳到第 3 页。
  - **队长已选：B 故事版（`story`）**。Adam 第一人称讲四个故事：一个决定（手腿分开）、一个难题（看得见量不出远近）、一次提速（187→98 ms）、一条规矩（操作票三问）。
  - 学术版（`paper`）留作评委追问时翻表格；路演版（`pitch`）备用。
- **演示视频**：`src/ui/media/demo_reel.mp4`（49.5 秒，1920×1080，带 Adam 旁白）。生成脚本 `src/video/make_reel.py`（PIL 画底图 + ffmpeg 叠加拼接，旁白是算力机 `/api/tts` 合成的 6 句 wav）。
- **入口**：Adam 页（`/assistant`）右上角「▶ 演示视频」「📽 技术报告」；语音说「看演示」「开始讲解」。
- **讲解语音**：每页 `<section data-say="…">` 就是讲解词（每段 ≤200 字）。`tts_warm.py` 会把所有 `data-say` 预先合成；改了讲解词必须在算力机上重跑它（机器人空闲时才会合成）。

## 队长定过的要求（不要违反）

1. **不讲左手 / 闲手 / "左臂往下掉"**，也不讲"微调数据不好"这类负面方向。经历要写成"我们克服的难题"。
2. **以图为主，文字少**。每页三四行以内。
3. **不要 AI 味**：不用深蓝渐变卡片、每页标题上的小标签、标题里单个彩色词、emoji 图标。规则见 `~/.claude/skills/de-ai-flavor/rules/ui_tells.md`。
4. **如实**：抓取成功率没有成规模统计；交到人手里没训练，现在放桌面；没有动态避障；推理优化只在 V1 上验证。不能写成已完成。
5. 时长 5 分钟以内；默认比赛模型是 V1。

## 视觉体系（v2，取自现场）

- 浅色地面底 + 地砖格；颜色只用赛场胶带的红 `#d7301f`、黄 `#f2c200`、绿 `#1a9648` 和黑。
- 左侧竖胶带颜色 = 当前讲到哪个区；底部路线条（绿→红→黄→绿）上的黑点 = 页码，翻页时滑动。
- 大图贴右边缘撑满（`.s.hero` + `.heroimg`，加 `.w` 更宽，加 `.fit` 完整显示不裁切）。
- 操作票用真表单样式（`table.tk`）。数字用 DIN 字体（`.big`）。
- 动效（照 `ppt-motion-studio` skill 的分轨思路，CSS 实现）：大图擦入 → 标题落位 → 说明分组跟进；`.big` 数字滚动；操作票逐行填入再打勾。

## 可用素材（都在 `src/ui/media/`）

| 文件 | 内容 |
|---|---|
| `p_hero.jpg` `p_floor.jpg` `p_table.jpg` | 演示视频里截的真机实拍（无路人）。`p_carry.jpg` 背景有人，别用 |
| `work.jpg` | 头部相机画面：黄框=模型见过的范围，绿框=找到的沙包 |
| `head.jpg` `wrist_l.jpg` `wrist_r.jpg` `see.jpg` | 三路相机画面、检测画面 |
| `floor.jpg` `field_measured_1116.png` `traj.png` | 地面俯视、卷尺实测图、真机轨迹 |
| `ui_adam.jpg` | Adam 页截图 |
| `loss_v3_1116.png` `qr.png` | 训练曲线、介绍页二维码 |
| `demo01_8x.mp4` `demo02_8x.mp4` `demo_reel.mp4` | 两段原始实拍、剪好的演示视频 |

## 怎么改、怎么看、怎么装

```bash
# 本地截图检查（把 /media/ 换成相对路径后用无头 Chrome 截）
S=<scratch>/deck; mkdir -p $S/media; cp src/ui/media/* $S/media/
sed 's#"/media/#"media/#g' src/ui/slides.html > $S/slides.html
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --hide-scrollbars \
  --window-size=1600,900 --virtual-time-budget=9000 --screenshot=$S/s4.png "file://$S/slides.html?v=story#4"

# 装到算力机（B70）。程序文件有只读锁：先 unlock，装完重建清单再 lock（规则见 docs/DEPLOY_RULES.md）
ssh -o ProxyCommand="tailscale nc %h %p" root@100.67.208.44 '/root/adam-data/tools/deploy_lock.sh unlock'
scp -o ProxyCommand="tailscale nc %h %p" src/ui/slides.html root@100.67.208.44:/root/adam-data/ui/
scp -o ProxyCommand="tailscale nc %h %p" src/ui/media/<新图> root@100.67.208.44:/root/adam-data/ui/media/
ssh -o ProxyCommand="tailscale nc %h %p" root@100.67.208.44 'cd /root/adam-data/ui && python3 make_manifest.py && /root/adam-data/tools/deploy_lock.sh lock && nohup python3 tts_warm.py > tts_warm.log 2>&1 &'
```

- `make_manifest.py` 必须跑：自检靠它判断程序文件有没有被覆盖。
- 改 `ui_server.py` 才需要重启面板；重启用 `/root/adam-data/tools/ui_idle.sh`（等没有任务在跑才重启，不打断任务）。
- 截图的虚拟时间给够 9 秒，否则截到动画半途。

## 接力后补记

- **算力机上的 `/slides` 现在打开是空白**：提交 `2a18a17` 把一行 `//` 注释和后面的 `const S=…` 写在了同一行，整段脚本报错，三套都不显示。本地 `src/ui/slides.html` 已修（注释改成 `/* */` 并换行），三套 24 页重新截图都正常。**已传到算力机**（11-16 凌晨），`make_manifest.py` 已跑，面板 18790 端口取到的 `/slides` 和本地文件校验和一致；旧文件备份为 `slides.html.bak_blank_1116`。**还没提交 git。**
- 同一次还改了两处小样式：居中的视频 / 二维码下方说明文字跟着居中；二维码去掉圆角。讲解词没动，不用重跑 `tts_warm.py`。
- `demo01_8x.mp4` `demo02_8x.mp4` 和两张封面图不在 `src/ui/media/`，在 `site/media/`（算力机上有）。本地截图要多拷这四个文件。

## 还没做 / 没验证的

- 三套幻灯片和演示视频**都没在真实浏览器里从头到尾看过、听过**，只看了截图。语速、翻页节奏、动效快慢需要人看一遍。
- 学术版字偏小偏密，没按"以图为主"重做，只换了一页。
- 演示视频里背景有路人入镜（内部屏幕播放）；公开介绍页 `huaikesong.winnielyu.com` **没有**放这套幻灯片和新视频，队长没说要放。
- 队长说"之后再加一个视频"：等现场录到新的整趟实拍后，替换 `make_reel.py` 里的两段源视频和时间点重新生成。
- `ppt-motion-studio` skill 解压在本机临时目录，没装进技能库；里面扇面开场、撕纸、无限轮播等效果没搬。
- 队长提过"八步电梯路演法"，没找到原文，路演版是按 钩子→痛点→方案→演示→做法→证据→边界→收尾 排的。

## 相关文件

`docs/pitch_8steps.md`（5 分钟讲稿）、`docs/judging_flow.md`（评审现场流程）、`src/ui/faq.json`（Adam 问答库 86 条）、`src/ui/assistant.html`（Adam 页）、`src/ui/tts_warm.py`（预合成语音）。
