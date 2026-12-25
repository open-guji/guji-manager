`guji pending add`：身份账里查不到的格缺省拒绝开卡（报「先 db pull --only feedback/uid/」），确实没账的才加 `--allow-no-u`。此前本机没取身份账时会悄悄开成无 u 的卡，对账（settle 只取有 u 条目的事件）与落票都配不上；全唐文 46 张已用 `guji uid items-u --write` 补齐。
