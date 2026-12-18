"""Bar chart of the policy comparison. Usage: python plot_results.py <results-dir>"""
import sys, os, json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

for f in font_manager.findSystemFonts():
    if any(k in f.lower() for k in ("wqy", "notosanscjk", "notosanssc", "msyh", "simhei", "pingfang")):
        font_manager.fontManager.addfont(f)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=f).get_name()
        break

d = sys.argv[1]
m = json.load(open(os.path.join(d, "results.json"), encoding="utf-8"))["mean"]
names = list(m)
fig, axs = plt.subplots(1, 2, figsize=(8, 3.2), dpi=150)
for ax, key, title, col in [(axs[0], "wrong_bin_pct", "送错区 (%)", "#c81e1e"), (axs[1], "manual_pct", "人工复核 (%)", "#d97706")]:
    v = [m[n][key] for n in names]
    ax.barh(names, v, color=col)
    for i, x in enumerate(v):
        ax.text(x, i, f" {x:.2f}", va="center", fontsize=9)
    ax.set_title(title, fontsize=10)
    ax.invert_yaxis()
    ax.set_xlim(0, max(v) * 1.3)
    ax.spines[["top", "right"]].set_visible(False)
axs[1].set_yticklabels([])
fig.suptitle("三种识别规则对比（5 轮 × 10,000 个包裹，传感器误读率为假设值）", fontsize=10)
fig.tight_layout()
fig.savefig(os.path.join(d, "policy_compare.png"))
print("ok")
