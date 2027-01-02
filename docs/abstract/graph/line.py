"""English role accuracy before and after fine-tuning. Sources: docs/results/F07_*portal_2026-12-14.txt (same 235 details)."""
import sys, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
for f in sys.argv[1:]: fm.fontManager.addfont(f)
plt.rcParams.update({"font.family": ["Noto Sans", "DejaVu Sans"], "font.size": 12, "text.color": "#20387E", "axes.labelcolor": "#3C4763", "xtick.color": "#3C4763", "ytick.color": "#3C4763"})
y = [0.877, 0.932]
fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=300)
ax.plot([0, 1], y, color="#20387E", lw=2.6, zorder=3)
ax.scatter([0], y[:1], s=70, color="#20387E", zorder=4); ax.scatter([1], y[1:], s=130, color="#F5B63C", edgecolor="#20387E", linewidth=2, zorder=5)
ax.annotate("0.877", (0, y[0]), (0, 12), textcoords="offset points", ha="center", fontsize=13, color="#3C4763")
ax.annotate("0.932", (1, y[1]), (0, 14), textcoords="offset points", ha="center", fontsize=20, fontweight="bold")
ax.set(xlim=(-.3, 1.3), ylim=(.84, .96), ylabel="Accuracy"); ax.set_xticks([0, 1], ["Base model", "THADAM model\n(after fine-tuning)"])
ax.set_yticks([.84, .86, .88, .90, .92, .94, .96]); ax.grid(axis="y", color="#E4E8F2", lw=.8); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
for s in ("left", "bottom"): ax.spines[s].set_color("#AEB7CE")
ax.set_title("Model accuracy on English complaints", fontsize=16, fontweight="bold", loc="left", pad=16)
fig.text(.5, .015, "Role of 235 scam details, synthetic test complaints not used in training. Vertical axis starts at 0.84.", ha="center", fontsize=8.5, color="#5A6480")
fig.tight_layout(rect=(0, .04, 1, 1)); fig.savefig(__file__.replace("line.py", "THADAM_accuracy_line_0.932.png"), facecolor="white")
