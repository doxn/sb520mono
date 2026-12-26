# Sb520 Mono

> ⚠️ 仅供学习使用，不建议正式用途，质量不做任何保证。

Sb520 Mono 是基于 JetBrains Mono 与思源黑体（Source Han Sans CN）合并、调整字格后生成的等宽字体家族。

- 半角目标字格：`520`
- 中文全角步进：`1040`
- 输出样式：Regular、Bold、Italic、Bold Italic
- Windows 家族名：`Sb520 Mono`
- 中文字符在 Italic / Bold Italic 中保持正立，不做几何倾斜

## 目录结构

```text
sb520.py                  # 构建与内置校验脚本
fonts-src/                # 上游源字体
fonts-sb520/              # 生成的四枚 TTF
OFL.txt                   # JetBrains Mono 与 Source Han Sans 的 OFL 1.1 许可
requirements.txt
```

## 构建

```powershell
python -m pip install -r requirements.txt
python sb520.py
```

默认输出到 `fonts-sb520/`。脚本会生成思源实例化缓存到 `build-cache/`，该目录可删除并自动重建。

如需输出到其他目录：

```powershell
python sb520.py --out-dir fonts-sb520-review
```

## 字形合并规则

同一 Unicode 码位同时存在于 JetBrains Mono 和思源黑体时，以 JetBrains Mono 为准；JetBrains Mono 未覆盖的字符由思源黑体补充。

JetBrains 常规字形在缩放后重新居中；超宽单格字形在缩放后仍超过 `510` 单位时进行额外横向收敛。编程连字、箭头、制表线和 Powerline 等依赖格距拼接或边缘出血的符号使用格距映射，并保留必要的纵向铺满关系。

思源黑体轮廓不做缩放：正步进从 `500` 扩展到 `520` 时平移 `10` 单位，全角步进从 `1000` 扩展到 `1040` 时平移 `20` 单位；零宽记号保持原坐标。

## 许可

本项目生成的字体是 JetBrains Mono 和 Source Han Sans CN 的修改/合并产物，整体继续适用 SIL Open Font License 1.1。完整版权声明与许可文本见 [OFL.txt](./OFL.txt)。

`Source` 是 Adobe 在美国和/或其他国家的商标；本项目使用独立家族名 `Sb520 Mono`，不使用上游保留字体名作为发布家族名。
