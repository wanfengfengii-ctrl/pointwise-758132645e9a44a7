# 榆桥影展口述接续服务

导聆员发布和放映拍表配套的口述稿。播出值班员推进放映拍，观众经由现场或归档听取实际播段，收班值班员按确认号、切换号和结清号查回记录。样例包含七段短稿，前两段同拍，第 3、4 段同文。

## 运行

需要 Python 3.11，使用标准库和 SQLite。

```sh
python3 -B check_project.py
python3 -B -m tests.test_day
```

回归入口由控制台提供。直接执行完整 unittest 套件也可使用 `python3 -B -m unittest discover`。演示在独立的临时班次库中经真实 HTTP 请求运行，核对现场、回听、返场及收班结果。

启动常驻班次时，初始化一次，在两个终端分别启动现场与回听。重复初始化补齐表结构并保留已有节目、推进和回执。现场读窗默认为两个任次，可用 `--window` 调整。

```sh
python3 -B -m air.http init shift-data
python3 -B -m air.http run live shift-data --port 8760 --peer-port 8761
python3 -B -m air.http run replay shift-data --port 8761 --peer-port 8760
```

服务绑定 127.0.0.1。两端以约定端口交接，重开时继续使用各自的库文件和端口。以正常的终端中断停止单端。保存班次时保留目录中的 SQLite 文件。回听暂不可达时现场仍可推进，再次推进或原号重投会尝试派送未受理的实播件。

## HTTP 接口

八个入口均为 POST，正文为一个 UTF-8 JSON 对象。ID 和段名使用非空字符串。`sheet_id`、`delivery_id` 和任次使用整数。业务拒绝为 HTTP 400，未知节目或查单对象为 404。正常等待、待件及待办均为 HTTP 200，依据结果的 `status` 区分。端间查询暂不可用时返回 503，切换和结清中的暂不可用会保留可续办状态。

| 端 | 路径 | 请求字段 | 成功或正常等待 |
| --- | --- | --- | --- |
| 现场 | `/publish` | `program, segments`，每段含 `tick, name, text` | `published`，返回 `sheet_id` 和编排结果 |
| 现场 | `/advance` | `program, advance_id, tick` | `advanced`，返回本次 `numbers`、`watermark`、采用的 `sheet_id` 和 `complete` |
| 现场 | `/live_read` | `program, after`，返场另带 `switch_id` | `delivered` 与 `segment`，或 `waiting` |
| 回听 | `/replay_read` | `program, session`，会话首次请求带 `start` | `delivered` 与 `delivery_id, segment`，或 `awaiting_archive` |
| 回听 | `/confirm` | `program, session, delivery_id, confirm_id` | `confirmed`，含原凭据和正式边界 `confirmed_through` |
| 现场 | `/switch` | `program, session, switch_id` | `switched`，含 `confirmed_through, cutoff, resume_after`，或 `pending` |
| 现场 | `/lookup` | `program, kind, id` | `kind` 为 `confirmation`、`delivery`、`switch`、`closeout` 或 `sheet`，返回原结果或当前待办 |
| 现场 | `/close` | `program, close_id` | `closed` 与 `coverage`，或 `pending` |

发布示例正文如下。

```json
{"program":"yq","segments":[{"tick":1,"name":"开场","text":"门廊的灯亮起。"},{"tick":1,"name":"门廊","text":"两人走出门廊。"}]}
```

`tick` 是非负整数，布尔值和小数无效。空白正文拒绝，合法正文保留原字符。同拍按提交位置编排。每次发布都保留一份可按号查询的固定单。一次节目的首次推进固定当时最新的节目单，之后使用原单。推进号、确认号、切换号和结清号各在自身类别内绑定原请求。已成立请求同号同参复领，异参拒绝。

现场的 `after` 表示最近一段的任次，起听时为 0。超过水位或下一段已经移出读窗时明确拒绝，下一段尚未实播则等待。实播段包含 `program, number, tick, position, name, text`。回听会话的 `start` 从 1 起算，待件保留下一取段位置。每个取段号绑定实际任次，取段不推进确认游标。确认只接受所属会话的下一连续任次。值班员也可用整型取段号查其关联确认。

每个回听会话用一个切换号续办返场。成功时，现场持有正式确认边界之后到现场截点为止的逐段原文。暂缺任次时返回 `pending`，待件期间回听仍可确认。切换成立后仍可复领旧确认回执，之前取出的段不能新增正式回听确认。用 `resume_after` 开始返场取段，之后逐次提交实际取得的任次。同一合法游标复取复用同一交付事实，跳跃游标拒绝。拿完欠段后以原截点衔接现场读窗。回听离线时，现场继续承接段与现场段的交付，并可按原号查询已成立切换。

结清在节目播完、待交接事项处理且回听事实可核对后成立。回听服务离线时，恢复服务后可按原结清号续办。清单按会话列出相邻任次区间和逐段真实出处，未确认的取段、尚未领取的承接段和等待均不计入。按原结清号复领封存时的清单。
