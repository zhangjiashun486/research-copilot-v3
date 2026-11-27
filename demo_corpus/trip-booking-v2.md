# 智驾游 V2 · 顺风车预约

基于团队版智驾游的行程与订单场景，独立实现一条可运行的预约链路。演示使用虚构车次和预约编号，确认步骤只更新本地预约状态。运行需要 Java 17、Maven 和 MySQL 9.7，使用 Spring Boot 4.0.8 与 Spring JDBC。

## 在本机运行

从本目录的 PowerShell 执行。脚本在本项目 `.runtime` 内生成数据库文件和本机凭据，通过 127.0.0.1 的 13318 连接 MySQL。演示 HTTP 端口为 8768。当前电脑已有 Maven 依赖缓存，可以加 `-Offline`。

```powershell
.\scripts\Start-Demo.ps1 -HoldSeconds 8
```

在第二个 PowerShell 窗口打开本目录，运行演示和验收脚本。它会打印两笔虚构预约的编号与结果。

```powershell
Invoke-RestMethod http://127.0.0.1:8768/api/rides
.\scripts\Verify-Demo.ps1 -ExpiryTimeoutSeconds 20
```

单独运行集成测试。测试使用同一个独立 MySQL 实例内的 `trip_booking_test` 库，演示使用 `trip_booking`。

```powershell
.\scripts\Start-LocalMySql.ps1
. .\scripts\Use-LocalEnv.ps1
mvn test
```

在启动窗口按 Ctrl+C 停止 Java，再运行 `.\scripts\Stop-LocalMySql.ps1` 关闭项目 MySQL。若 MySQL 安装在其他目录，启动和停止脚本均接受 `-MySqlBin`。数据库端口在首次初始化时通过 `-DatabasePort` 指定，后续使用同一端口。HTTP 端口可通过 `-Port` 修改。

## 预约接口

- `GET /api/rides` 查询车次。返回总座位 `capacity`、已占 `occupiedSeats` 和余座 `availableSeats`。
- `GET /api/rides/{rideId}` 查询单个车次。演示车次编号为 101 和 102。
- `POST /api/rides/{rideId}/bookings` 占座。发送 JSON `{"seats":1}`，成功返回 201 和 `HELD` 预约。
- `POST /api/rides/{rideId}/bookings/{bookingId}/confirm` 确认占座。成功返回 200 和 `CONFIRMED`。
- `POST /api/rides/{rideId}/bookings/{bookingId}/cancel` 取消占座或已确认预约。成功返回 200 和 `CANCELLED`。
- `GET /api/rides/{rideId}/bookings/{bookingId}` 同时查询当前状态与按事件编号排列的时间线。事件时间和占座截止时间均为 Unix 毫秒。

三个 POST 都需要 `Idempotency-Key`。新操作使用新键，原请求重试沿用原键。原键和相同输入会原样返回首次业务结果，包括库存不足等业务失败。同一键用于不同操作或输入时返回 409 `IDEMPOTENCY_CONFLICT`。例如，占座重试会返回当时的 `HELD`，当前状态通过 GET 取得。结构不合法的输入返回 400，缺少车次或预约返回 404，库存不足或状态不允许时返回 409。

## 库存与事务

`HELD` 与 `CONFIRMED` 占用座位。取消将座位还给车次。当前时间等于或超过截止时间时，仍处于 `HELD` 的预约变为 `EXPIRED`。每次写请求先检查该车次的到期占座，默认每秒运行一次定时扫描。查询只读取已提交的状态，因此刚到截止时间的占座可能在扫描提交前短暂显示为 `HELD`。

修改预约的事务先取得幂等请求键，再对对应车次执行 `SELECT … FOR UPDATE`。同一车次的库存写入顺序由 InnoDB 的行锁决定。座位、预约、时间线和幂等响应一并提交。写入异常会回滚这些更改，原请求可用同一键重试。定时任务分别锁定每个候选车次，在锁内重新检查到期条件。

参阅 [验收记录](docs/验收记录.md) 和 [方案与复做路线](docs/方案与复做路线.md)。

# 智驾游 V2 · 2026-11-27 验收记录

环境为本机 Java 17.0.18、Spring Boot 4.0.8、MySQL 9.7。测试库 `trip_booking_test` 与演示库 `trip_booking` 位于本项目的 MySQL 13318 实例。打包后的应用通过 127.0.0.1:8768 提供 HTTP。

## MySQL 集成测试

`mvn -o package` 运行 13 项测试。失败 0、错误 0、跳过 0，生成 `target/trip-booking-v2-1.0.0.jar`。

- 验证占座、确认、取消各阶段的库存与事件，取消后再次提交新键不会重复归还库存。
- 验证占座、确认、取消的同键重放和同键改操作的冲突。库存不足结果会重放，旧座位释放后可以用新键提交。
- 验证截止时间边界、定时扫描只释放未确认占座，以及写请求能收回已过期的库存。
- 两线程争同一最后席位得到一个 201、一个 409。相同键并发创建一个预约、一条事件。确认和取消并发后，终态与库存一致。
- 用测试库的临时 MySQL 触发器强制事件写入失败。预约、库存和幂等键一起回滚。移除触发器后同一键能成功重试。
- 验证缺少车次、预约不属于车次和非法输入。
- 验证示例 SQL 以 UTF-8 导入，中文路线从数据库查询后完整保留。

## 已打包应用的 HTTP 验收

设置占座期限 8 秒，运行 `scripts/Verify-Demo.ps1 -ExpiryTimeoutSeconds 20`，进程返回 0。

- 演示车次 101 的预约 3 经过 `HELD → CONFIRMED → CANCELLED`，余座恢复为 2。
- 再次发送原占座请求得到完全相同的 HTTP 201 响应体。同一个键改请求席数返回 409，填写小数席数返回 400。
- 预约 4 创建后仅使用 GET 轮询，由定时任务推进为 `EXPIRED`。过期事件在截止时间后写入，余座恢复为 2。
- 从 HTTP 响应原始字节按 UTF-8 解码，车次 101 的出发地为“演示起点 A”。

演示脚本每次生成新幂等键，之后再次运行时预约编号会变化。项目的功能与工程证据由 Codex 完成，供后续复做。
