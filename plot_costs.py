"""Reproduce the point 5 comparison using the team's reports (points 3 and 4)."""
from pathlib import Path
import csv
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

OUT = Path(__file__).resolve().parent
USD_RUB = 81.904
GPU_SECONDS = (208.56 / 8000 + 106.56 / 200) * 1.4
CAPACITY = int(300 * 3600 * 0.99 / (0.8 * GPU_SECONDS))
PLOT_MAX = 2_200_000
SCENARIOS = (1_000, 30_000, 500_000)
API = {"Nova Micro API": 0.000717176, "Nova Lite API": 0.00123770,
       "GPT-OSS 20B API": 0.0016470566784}
SERVER = {"Свой сервер": 19_320, "Колокейшн": 30_000, "Аренда (27 тыс.)": 27_000,
          "Аренда (37 тыс.)": 37_000}
COLORS = ["#117C70", "#4276AA", "#7056A3", "#B45B27", "#9E3F62", "#7B8794", "#48515D"]

def langfuse(n):
    """Prorated usage model from point 3, 5 units per successful task (trace + 4 observations)."""
    u = np.asarray(n, dtype=float) * 5
    return np.where(u <= 50_000, 0, USD_RUB * (
        29 + 8 * np.clip(u - 100_000, 0, 900_000) / 100_000
        + 7 * np.clip(u - 1_000_000, 0, 9_000_000) / 100_000
        + 6.5 * np.clip(u - 10_000_000, 0, 40_000_000) / 100_000
        + 6 * np.maximum(u - 50_000_000, 0) / 100_000))

def costs(n):
    shared = float(langfuse(n))
    return {**{k: shared + r*n for k,r in API.items()},
            **{k: shared + f if n <= CAPACITY else None for k,f in SERVER.items()}}

def rub(v):
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")

def main():
    np.testing.assert_allclose(langfuse([1000, 30000, 500000]), [0,2702.832,16872.224], atol=1e-8)
    for n in SCENARIOS:
        print(n, {k: rub(v) for k,v in costs(n).items()})
    points = sorted(set(range(0, PLOT_MAX + 1, 25_000)) |
                    set(SCENARIOS) | {10_000,10_001,20_000,200_000,2_000_000,CAPACITY,CAPACITY+1,PLOT_MAX})
    with (OUT/"cost_comparison.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["tasks_per_month","langfuse_rub",*API,*SERVER])
        for n in points:
            writer.writerow([n,f"{float(langfuse(n)):.2f}",*[f"{v:.2f}" if v is not None else "" for v in costs(n).values()]])
    with (OUT/"break_even.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f); writer.writerow(["server","api","theoretical_tasks_per_month","within_capacity"])
        for name,fixed in SERVER.items():
            for model,rate in API.items():
                n=fixed/rate
                writer.writerow([name,model,f"{n:.0f}",n<=CAPACITY])
                assert n>CAPACITY
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":11,
                         "axes.spines.top":False,"axes.spines.right":False,
                         "axes.titleweight":"bold","axes.labelcolor":"#334155",
                         "text.color":"#182638","xtick.color":"#475569","ytick.color":"#475569"})
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(12, 10), gridspec_kw={"height_ratios":[1.45,1]})
    fig.subplots_adjust(left=.10,right=.965,top=.88,bottom=.135,hspace=.49)
    fig.text(.10,.960,"Экономика LLM-пайплайна",fontsize=24,weight="bold")
    fig.text(.10,.925,"Чекпоинт 3 · пункт 5  |  API выгоднее одного GPU-сервера в пределах его мощности",fontsize=12,color="#475569")
    x=np.unique(np.r_[np.linspace(0,PLOT_MAX,1800),10000,10001,20000,200000,2000000,CAPACITY,SCENARIOS])
    shared=langfuse(x)
    xs=x[x<=CAPACITY]
    shared_server=langfuse(xs)
    cap_m=CAPACITY/1e6
    for i,(name,rate) in enumerate(API.items()):
        ax.plot(x/1e6,(shared+rate*x)/1000,label=name,color=COLORS[i],lw=2.2)
        bx.plot(x/1e6,rate*x/1000,color=COLORS[i],lw=2.2)
    for i,(name,fixed) in enumerate(SERVER.items(),3):
        ax.plot(xs/1e6,(shared_server+fixed)/1000,label=name,color=COLORS[i],ls="--",lw=1.8)
        bx.plot(xs/1e6,np.full_like(xs,fixed/1000),color=COLORS[i],ls="--",lw=1.8)
    for a in (ax,bx):
        a.set_xlim(0,PLOT_MAX/1e6)
        a.axvspan(cap_m,PLOT_MAX/1e6,color="#94a3b8",alpha=.12)
        a.axvline(cap_m,color="#344054",lw=1.4,ls=":")
        a.axvline(.5,color="#94a3b8",lw=1,ls=":")
        a.set_xlabel("Решённые задачи в месяц, млн")
        a.set_xticks([0,.5,1,1.5,cap_m,2])
        a.xaxis.set_major_formatter(FuncFormatter(lambda v,p: f"{v:.2f}".rstrip("0").rstrip(".").replace(".",",")))
        a.grid(axis="y",alpha=.20)
        a.set_axisbelow(True)
    ax.set_title("Полный месячный бюджет: токены / сервер + Langfuse",loc="left",pad=12)
    ax.set_ylabel("тыс. ₽ / месяц")
    ax.legend(loc="upper left",ncol=2,fontsize=9,frameon=False)
    ax.set_ylim(bottom=0)
    for n in SCENARIOS[:2]:
        ax.axvline(n/1e6,color="#94a3b8",lw=.8,ls=":")
    ax.annotate("Пилот 1 тыс. / база 30 тыс.",xy=(.03,3),xytext=(.13,1),
                arrowprops={"arrowstyle":"->","color":"#94a3b8"},fontsize=9,
                bbox={"boxstyle":"round,pad=.2","fc":"white","ec":"none"})
    ax.annotate("Предел сервера\n1,71 млн",xy=(cap_m,85),xytext=(1.80,80),
                arrowprops={"arrowstyle":"->","color":"#475569"},fontsize=10)
    ax.annotate("500 тыс. — крупный сценарий",xy=(.5,17.23),xytext=(.63,9),
                arrowprops={"arrowstyle":"->","color":"#64748b"},fontsize=9)
    bx.set_title("Без общего платежа Langfuse: разница между вариантами",loc="left",pad=10)
    bx.set_ylabel("тыс. ₽ / месяц")
    bx.set_ylim(0,41)
    bx.axvspan(0,cap_m,color="#117c70",alpha=.035)
    bx.annotate(f"GPT-OSS API: {rub(CAPACITY*API['GPT-OSS 20B API']/1000)} тыс. ₽\nСвой сервер: 19,32 тыс. ₽",
                xy=(cap_m,CAPACITY*API["GPT-OSS 20B API"]/1000),xytext=(.85,9),fontsize=10,
                arrowprops={"arrowstyle":"->","color":COLORS[2]},
                bbox={"boxstyle":"round,pad=.35","fc":"white","ec":"#cbd5e1"})
    bx.text(.08,22.0,"Расчётные пересечения вне диапазона:\n11,73 млн (GPT-OSS API) · 26,94 млн (Nova Micro)",
            fontsize=10,bbox={"boxstyle":"round,pad=.45","fc":"white","ec":"#cbd5e1"})
    fig.text(.10,.045,"Источник: main03, пункт 3 и исправленный пункт 4. 1 000 — пилот; 30 000 — базовая нагрузка;\n500 000 — крупный сценарий. Предел сервера: один поток, 80% заявок за 300 пиковых часов.\nСерая область — за пределами мощности одного узла; линии сервера там отсутствуют. Мощность — оценка, не замер.",fontsize=9,color="#64748b")
    fig.savefig(OUT/"cost_comparison.png",dpi=180,facecolor="white")
    plt.close(fig)
    # Detail view of the three team scenarios, with identical cost assumptions.
    fig,ax=plt.subplots(figsize=(11,5.8))
    labels=list(API)+list(SERVER); positions=np.arange(3)
    for i,name in enumerate(labels):
        vals=[costs(n)[name]/1000 for n in SCENARIOS]
        ax.bar(positions+(i-3)*.106,vals,width=.10,label=name,color=COLORS[i])
    ax.set_xticks(positions,["1 000\nПилот","30 000\nБазовый","500 000\nКрупный"])
    ax.set_ylabel("Полные расходы, тыс. ₽ / месяц")
    ax.set_title("Три сценария нагрузки: API дешевле локального запуска",loc="left",pad=14)
    ax.grid(axis="y",alpha=.2); ax.set_axisbelow(True)
    ax.legend(ncol=3,loc="upper left",fontsize=9,frameon=False)
    ax.set_ylim(0,65)
    for i,n in enumerate(SCENARIOS):
        ax.text(i-.32, max(costs(n)["Nova Micro API"]/1000,.0)+.7,
                rub(costs(n)["Nova Micro API"])+" ₽",color=COLORS[0],fontsize=9,ha="center",weight="bold")
    fig.tight_layout(); fig.savefig(OUT/"scenario_comparison.png",dpi=180,facecolor="white")
    plt.close(fig)

if __name__ == "__main__":
    main()
