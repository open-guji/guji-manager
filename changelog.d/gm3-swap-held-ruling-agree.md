换包合并：停落名单上的格书文 □ 不填（人裁也一样），报告单列 stop_held_blank，写明「在停落名单上，另有用户裁定某字，与新包一致／不一致」，不记成无依据；load_ai_hold 报告多出 stop_held_val，merge_chars 多出可选参数 held_ruling。
换包／land：停落名单读不出时 load_ai_hold 抛 StopListUnreadable，land_text 不再吞成「读不到裁定」，直接停。
