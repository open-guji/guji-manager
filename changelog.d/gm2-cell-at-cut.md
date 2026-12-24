### 变更
- `guji cell at` 认备选切法：`--products <产物根>`（每册目录含 cell_shrink/、char_decide/）给了，就按这一列收尾定下的切法（alt_cols 用 alt_columns 的框，否则 columns）核书文 cord 框，结果新增「切法」列（主／备选）；两份框都对不上（IoU<0.5）按「核不上」报原因，不猜。没给产物目录时「切法」写「未核」，行为同前。注意 cell_shrink 的 x 与 cord 的 x 方向相反（x_cord＝页宽−x），已按页宽翻转。Python：`Vol.products` 设了产物目录，`locate` 同样返回「切法」。
