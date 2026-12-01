# 夜校速写绘图台

社区夜校教师录入带编号的窗框、檐线等教学笔画。绘图员领固定稿，在装夹纸上按笔路开动。设备夹具报告实落或空走。讲评员收取绘完的纸，凭实绘首执复看每个教学步骤。

## 运行

使用 Python 3.11 标准库。在项目根目录运行 `python3 -B check_project.py` 执行完整回归。该入口由控制台物化。`python3 -B -m tests.support` 使用课堂样例启动两台服务、调用真实 HTTP 并验证缺笔补画及交件。演示与回归各用独立临时目录和临时端口。

需要手动办理时，先准备仓库外的运行目录，再启动两个本机服务。`--db` 可替换为该目录中的绝对路径。

```sh
python3 -B -m issue.teacher_http serve --db ../teacher.sqlite3 --port 8040 --plot-url http://127.0.0.1:8041 --session evening
python3 -B -m plot.plotter_http serve --db ../plot.sqlite3 --port 8041 --teacher-url http://127.0.0.1:8040
```

服务只绑定 IPv4 回环地址，面向同一台受信任机器。两个运行进程使用不同数据库。重开时沿用原文件，已有纸张沿用首次装夹场次。HTTP 参数和结果为 JSON，ID 区分大小写，路径中的 ID 需进行 URL 编码。

## 备课、领取和交件

| 服务 | 请求 | JSON 和结果 |
| --- | --- | --- |
| 教师 | `POST /sheets` | `paper_id, width, height, orientation`。返回原纸、闭合边界、场次装夹和状态。正向为 `portrait` 或 `landscape`。 |
| 教师 | `POST /previews` | `paper_id, strokes`。每笔用 `stroke_id, start, end, color, requires`，端点为两元素整数数组，`requires` 可省略。返回 `draft_id, revision, paper, strokes, order`。 |
| 教师 | `POST /releases` | `draft_id`。返回包含 `release_id` 的独立冻结副本。 |
| 教师 | `POST /tickets` | `ticket_id, paper_id, release_id`。返回完整的 `ticket_id, paper, release` 随件。 |
| 绘图 | `POST /pickups` | `paper_id` 为实际装夹纸，`ticket` 为签出的完整随件。返回 `task_id, ticket_id, paper_id, release_id, next_stroke_id, in_flight_attempt_id, ink_count`。 |
| 绘图 | `POST /strokes` | `task_id, attempt_id, stroke_id`。返回开动状态及冻结笔画。本次尝试已结清时复领原结局。 |
| 绘图 | `POST /outcomes` | `attempt_id, outcome`，结局为 `inked` 或 `empty`。返回结清状态及 `receipt`，空走为 `null`。 |
| 教师 | `POST /deliveries` | `delivery_id, ticket_id`。返回纸号、固定稿号、领单号及有序 `receipts`。 |
| 教师 | `GET /sheets/{id}/delivery` | 返回已签存的原交件。 |

还可在教师台读取 `GET /sheets/{id}`、`GET /previews/{id}`、`GET /releases/{id}`、`GET /tickets/{id}`、`GET /deliveries/{id}`，在绘图台读取 `GET /tasks/{id}`。签发核对、领用确认和实绘快照通过两台之间的内部 HTTP 通道传递。签单与独占用纸同时提交。只有固定领用需要教师台在线，现场结局由绘图台提交。教师台签交时联机取得实际首执，签交重投可复读已保存交件。

纸面坐标包含 `0 ≤ x ≤ width` 和 `0 ≤ y ≤ height` 的端点。正向声明坐标轴组合，宽高分别对应 x、y。保留端点顺序、笔色及从零计的登记序 `ordinal`。每一步从当前所有前置齐备的笔中选择登记序最早者。可预览空笔路，非空稿才可冻结。未知记录返回 404，输入形状、非法尺寸或正向返回 400，笔画及其前置错误返回 422，错误 `stroke_ids` 列出相关原笔。占用、串件、同号改参、在途或越序冲突返回 409。未齐交件返回 409 与 `missing`。实际落墨位置从一开始，空走不占位置。

在教师台所在机器上，把完整修改稿写入含 `strokes` 的 JSON 文件，执行 `python3 -B -m issue.teacher_http revise --db ../teacher.sqlite3 --draft-id 原草稿号 --input 修改稿.json`。维护命令使用预览的同一套校验。原冻稿继续可读。夹具结局可通过 `python3 -B -m plot.device --plot-url http://127.0.0.1:8041 --attempt-id 原尝试号 --outcome inked` 放行。回归和演示也可使用 `DeviceFixture.stage` 暂存结局，稍后用 `release` 送达。

`sheet/` 管理纸、装夹和用纸状态，`draft/` 管理笔画、确定笔路和核验版本，`issue/` 管理固定随件和教师服务，`plot/` 管理现场任务、设备结局和实绘，`delivery/` 核对并签存交件。`samples/classroom.json` 给出一张课堂示范纸及其预期笔路。
