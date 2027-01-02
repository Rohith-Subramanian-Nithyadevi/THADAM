"""Combined model results. Accuracy: docs/results/F07_*portal_2026-12-14.txt (English, 235 details, same test).
P/R/F1: payment_destination, thadam-roles run 3, docs/results/F07_thadam-roles-v3-4b_2026-12-15.txt (293 details)."""
import sys, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
for f in sys.argv[1:]: fm.fontManager.addfont(f)
NAVY, AMBER, INK, SOFT = "#20387E", "#F5B63C", "#3C4763", "#5A6480"
plt.rcParams.update({"font.family": ["Noto Sans", "DejaVu Sans"], "font.size": 11.5, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK})
fig, (a, b) = plt.subplots(1, 2, figsize=(11.5, 4.9), dpi=300)
y = [0.877, 0.932]
a.plot([0, 1], y, color=NAVY, lw=2.6, zorder=3)
a.scatter([0], y[:1], s=65, color=NAVY, zorder=4); a.scatter([1], y[1:], s=130, color=AMBER, edgecolor=NAVY, linewidth=2, zorder=5)
a.annotate("0.877", (0, y[0]), (0, 12), textcoords="offset points", ha="center", fontsize=13, color=INK)
a.annotate("0.932", (1, y[1]), (0, 14), textcoords="offset points", ha="center", fontsize=20, fontweight="bold", color=NAVY)
a.set(xlim=(-.35, 1.35), ylim=(.84, .96), ylabel="Accuracy (axis starts at 0.84)")
a.set_xticks([0, 1], ["Base model", "THADAM model\n(after fine-tuning)"]); a.set_yticks([.84, .86, .88, .90, .92, .94, .96])
v = [0.907, 0.894, 0.900]
b.bar(range(3), v, width=.5, color=[NAVY, NAVY, AMBER], zorder=3)
for i, x in enumerate(v): b.text(i, x + .02, f"{x:.3f}", ha="center", fontsize=20 if i == 2 else 13, fontweight="bold" if i == 2 else "normal", color=NAVY if i == 2 else INK)
b.set(xlim=(-.5, 2.5), ylim=(0, 1.08), ylabel="Score"); b.set_xticks(range(3), ["Precision", "Recall", "F1 score"]); b.set_yticks([0, .2, .4, .6, .8, 1])
for ax, t, s in ((a, "Accuracy on English complaints", "Role of 235 scam details"), (b, "F1 score for payment destinations", "293 UPI IDs, accounts and links where money was sent")):
    ax.grid(axis="y", color="#E4E8F2", lw=.8); ax.set_axisbelow(True)
    for k in ("top", "right"): ax.spines[k].set_visible(False)
    for k in ("left", "bottom"): ax.spines[k].set_color("#AEB7CE")
    ax.text(0, 1.13, t, transform=ax.transAxes, fontsize=15, fontweight="bold", color=NAVY); ax.text(0, 1.06, s, transform=ax.transAxes, fontsize=10.5, color=SOFT)
fig.text(.5, .02, "Two separate tests of the fine-tuned local model, December 2026, on synthetic complaints not used in training.", ha="center", fontsize=9.5, color=SOFT)
fig.tight_layout(rect=(0, .05, 1, .99), w_pad=4); fig.savefig(__file__.replace("combined.py", "THADAM_model_results.png"), facecolor="white")
