点名关（收单 resolve_items、落票 _resolve_items、pending resolve）统一走 settle_sync.named_close_filter＝对账同一套依据判断，没依据拒、依据读不到一个都不关；pending-settle 硬闸拒绝用退出码 77，settle_step 报 refused（整步非 0，不当跳过）。
