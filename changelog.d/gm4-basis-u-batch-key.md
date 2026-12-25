basis-supplement：老事件是 ~u 批（按 u 写的）、target.key 为空时，补依据不再照抄空键——按 u 到现行账取当前格号填上（册前缀跟同册旧键／包目录名），取不到就拒收单列；干跑和真写共用同一道「单字决定 target.key 非空」检查，免得干跑过、`guji decision from-events` 才报缺 cellKey（SJ 史記 12-25）。
basis-supplement --apply 的收尾提示改成实际写出的文件路径＋`guji decision push <ws>`（写的是决定行，不走 from-events）；`guji decision from-events` 读到决定行格式的文件时直接说明「请用 decision push」，不再报缺 cellKey。
