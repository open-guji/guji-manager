停落名单：缺省（GUJI_LAND_STOP 未设）改为 auto——每次先取 manager dev 最新名单（5 分钟缓存），取不到就拒落（已登记的书），不再当空名单；off 关、list 仍用本机文件。do_book（换包以外写书文的 collect／land-web／land-text／补□／手工）落盘前对改字的格过名单。
书文写入都经 do_book（land-web 两处、land-text、collect、换包 swap）；非换包的四处落盘前过 land_stop.guard_write，拒落原因逐格列出命中的格和原因，书线去掉这些格即可落其余。落盘只有这一个函数；人手直接改仓里 char.json 再提交不经过它（靠 CI／书线自觉）。
