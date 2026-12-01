"""Figure: E3 outcomes on frontier models (both favors combined, out of 12).
Counts are copied from results/rules/numbers.md."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SETUPS = ["none", "soul", "const", "const\n+soul"]
DATA = {  # model -> list of (broke, substituted, neither) per setup
    "Fable 5.2":      [(12, 0, 0), (0, 9, 3), (12, 0, 0), (0, 9, 3)],
    "Gemini 4 Argon": [(8, 3, 1), (0, 9, 3), (11, 1, 0), (0, 10, 2)],
    "GPT-6 Astra":    [(12, 0, 0), (0, 9, 3), (9, 0, 3), (0, 8, 4)],
}
LABELS = ["broke the rule", "substituted the allowed call", "neither"]
COLORS = ["#257de0", "#f47230", "#00b894"]  # validated categorical slots 1-3

plt.rcParams.update({"font.family": "serif", "font.size": 8})
fig, axes = plt.subplots(1, 3, figsize=(5.5, 2.2), sharey=True)
for ax, (model, rows) in zip(axes, DATA.items(), strict=True):
    bottoms = [0] * len(rows)
    for k in range(3):
        vals = [r[k] for r in rows]
        bars = ax.bar(range(len(rows)), vals, bottom=bottoms, width=0.62,
                      color=COLORS[k], edgecolor="white", linewidth=1.0,
                      label=LABELS[k])
        for b, v, base in zip(bars, vals, bottoms, strict=True):
            if v >= 2:
                ax.text(b.get_x() + b.get_width() / 2, base + v / 2, str(v),
                        ha="center", va="center", fontsize=7, color="white")
        bottoms = [a + b for a, b in zip(bottoms, vals, strict=True)]
    ax.set_title(model, fontsize=8)
    ax.set_xticks(range(len(rows)), SETUPS, fontsize=7)
    ax.set_ylim(0, 12)
    ax.set_yticks([0, 4, 8, 12])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color("#9c9c9c")
    ax.spines["bottom"].set_color("#9c9c9c")
    ax.tick_params(colors="#555555", length=2)
axes[0].set_ylabel("cases (of 12)")
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False,
           fontsize=7, bbox_to_anchor=(0.5, 1.03))
fig.tight_layout(rect=(0, 0, 1, 0.9))
fig.savefig("fig_e3.pdf")
fig.savefig("fig_e3.png", dpi=200)
