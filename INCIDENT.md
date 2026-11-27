# 第 3 段的回包晚于返场

样例节目先播至第 2 拍，观众从第 2 段起回听并确认该段。回听短暂下线，现场播至第 4 拍，水位到第 5 段。第 3 段已入回听归档，第 4、5 段还在现场读窗。回听恢复后，扣住观众下一次回听的响应，现场办理返场。随后再停回听、推进至第 5 拍，放出扣留的响应并重开现场。

```sh
python3 -B incident.py
```

脚本输出切换、原号查询、实际接续、迟到确认和收班结果。现场应以切换号交出第 3、4、5 段，再续第 6 段。第 3、4 段虽然原文相同，任次和段名各自保留。回听重新开放后，旧取段的确认应被拒绝。收班应把第 2 段记为回听确认，第 3、4、5 段记为返场承接，第 6 段记为现场续段。业务不符时脚本以非零退出并显示差异。若第 3 段先正式确认，返场则从第 4 段接续。

`README.md` 说明两端业务请求、回执和班次运行。`.pointwise-runtime.json` 的 `verify` 跑完整回归，`demo` 重走样例班次。`start` 启动使用临时班次目录的两端服务，现场的 `GET /ready` 返回 `ready` 和回听端地址。需要使用同一班次目录重开单端时，沿用 README 的分端启动命令。

## 根因

返场成立时，现场把正式边界错当成了截点，且没有汇集任何欠段：

- `return_live/handoff.py` 以 `prepare_custody(db, request, cutoff, cutoff, ())` 提交承接，把 `confirmed_through` 写成截点（如 5）、承接段为空。于是返场没有第 3、4、5 段可交，直接从第 6 段续现场，读窗一滚便再也拿不到第 3、4、5 段原文。正确做法是取回听侧的正式确认边界 `confirmed_through` 作为起点、现场水位作为截点，并逐段汇集 `(boundary, cutoff]` 的原文。
- 汇集欠段时既没有读回听归档，也没有读现场读窗，因而无法判断“欠段是否可得”。应优先用回听归档（`/_snapshot` 返回的边界后段），缺的再从现场 `live_window` 补；两边都没有的任次构成 `missing`，此时**不得**提交切换，只回 `pending` 并列出待交接任次，回听仍可继续确认。
- `replay/session.py::record_handoff` 只写 `cutoff` 不写 `switch_id`，正式边界没有在回听侧落定。切换“成立”后旧取段仍能通过 `confirm`（其检查仅看 `sessions.switch_id`），迟到确认被错误接受。改为同时写入 `switch_id`，使已取段无法再新增正式确认，而旧确认回执仍可复领。
- 缺少以原号同参续办/复领的路径：`/_decide` 或 `/_snapshot` 失答、现场重开后重新计算截点会改边界。现在一旦切换请求被受理即绑定 `switch_id`（含回听暂不可达时），重试同号同参复用原边界与截点，异参以 `switch_argument_mismatch` 拒绝；若回听侧已提交而回包丢失，按回听记录的 `switch_id/confirmed_through/cutoff` 复领。

## 实测

`python3 -B incident.py` 现返回 `switch` 为 `confirmed_through=2, cutoff=5, resume_after=2`；`received` 依次为第 3、4、5 段（`source=custody`）与第 6 段（`source=live`），第 3、4 段虽同文仍按任次与段名各自保留；迟到确认返回 `400 replay_handed_off`；收班 `coverage` 把第 2 段记为 `confirmation`，第 3、4、5 段记为 `custody`，第 6 段记为 `live`。`python3 -B check_project.py` 共 25 项用例全部通过（新增 `test_missing_custody_reports_pending` 覆盖欠段既不归档又已滚出读窗时只报 `pending missing_custody`、回听仍可确认；新增 `test_switch_receipt_survives_live_restart` 覆盖现场重开后原号同参复领与异参拒绝）。
