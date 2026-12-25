决定写入：同 id 不同内容必须报错（`submit_many`／`submit` 写后核库里同 id 行，不同抛 `IdCollision`），不再被中心库按同 id 静默吞掉（脉经 13 格）；`decisions_sync.push_pending` 遇撞号把那几条换成带内容指纹的新 id 再交（`event_ids.fp_id`，补依据用同一做法）。
