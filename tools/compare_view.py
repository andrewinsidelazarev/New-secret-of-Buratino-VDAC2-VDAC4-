"""Write a standalone local viewer for the measured frame pairs. No web server required."""
import csv
import json
from pathlib import Path
from hashlib import sha256

OUT=Path('Build/frames/android_R8')
ROOT=Path('assets/reference/android_R8')
SCENES={'walk':'11_walk','inventory':'12_crossing','stairs':'13_stairs'}

def rows(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))

def build():
    pairs={}
    digest=sha256(Path('Build/Buratino_VDAC2_4.spg').read_bytes()).hexdigest()
    for lang in ('ru','en'):
        base=OUT/lang
        assert json.loads((base/'comparison.json').read_text())['spg_sha256']==digest
        pairs[lang]={}
        for label in ('opening',*SCENES):
            group=[]
            trace=rows(base/(label+'.csv'))
            scroll=rows(base/'scroll.csv') if label=='walk' else []
            for i,r in enumerate(trace):
                if label=='opening':
                    name='intro' if r['spg_screen']=='intro_1' else r['spg_screen']
                    original=r['android_clip']+'/%05d.png'%int(r['android_frame'])
                    port=name+'.png'
                    stamp=i*1000000
                else:
                    original=SCENES[label]+'/'+r['android_png']
                    port=label+'/%05d.png'%i
                    stamp=int(r['android_us'])
                assert (ROOT/lang/original).is_file() and (base/port).is_file()
                group.append([original,port,stamp,int(r['different_pixels']),float(r['mean_abs_channel']),
                              int(scroll[i]['spg_minus_android_px']) if scroll else None])
            pairs[lang][label]=group
    data=json.dumps(pairs,separators=(',',':'))
    (OUT/'compare.html').write_text(PAGE.replace('@@DATA@@',data).replace('@@HASH@@',digest),encoding='utf-8')
    print('Verified frame pairs',sum(len(g) for v in pairs.values() for g in v.values()))

PAGE="""<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Буратино · Покадровое сравнение</title>
<style>
*{box-sizing:border-box}body{max-width:2150px;margin:auto;padding:2vw;background:#10171d;color:#eef4f7;font:16px/1.5 system-ui,sans-serif}
h1{font-size:clamp(21px,2vw,32px);font-weight:620;margin:0 0 .6em}button,select{background:#1d2b37;color:#eef4f7;border:1px solid #495d69;padding:8px 13px;border-radius:6px;font:inherit;cursor:pointer}
button:hover,select:hover{border-color:#59e2ce}.bar,section,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
input{accent-color:#59e2ce}#range{flex:1;min-width:120px}.deck{position:relative;display:grid;grid-template-columns:1fr 1fr;gap:12px;isolation:isolate}
figure{margin:0;min-width:0}img{background:#000;display:block;width:100%;aspect-ratio:4/3;image-rendering:pixelated}
figcaption{padding:9px 0;color:#9eb6c5;font-size:14px}.diff{display:block;max-width:1024px;margin:auto}
.diff figure+figure{position:absolute;inset:0;mix-blend-mode:difference}.diff figcaption{visibility:hidden}
section{margin:10px 0}output{color:#59e2ce;font-variant-numeric:tabular-nums}p{color:#a7bac7;margin:.45em 0;overflow-wrap:anywhere}
footer{padding:1em 0;border-top:1px solid #304554;margin-top:1em}audio{max-width:100%;height:34px}small{color:#9eb6c5}
</style>
<h1>Новая тайна Буратино · Сравнение кадров</h1>
<div class="bar"><select id="lang" aria-label="Язык"><option value="ru">Русский</option><option value="en">English</option></select>
<select id="clip" aria-label="Сцена"><option value="walk">Ходьба</option><option value="stairs">Лестница</option><option value="inventory">Предметы</option><option value="opening">Вступление</option></select>
<label><input type="checkbox" id="difference"> Показать разницу</label><output id="metrics"></output></div>
<div class="deck" id="deck"><figure><figcaption>Android 1.0.2 R8</figcaption><img id="a" alt="Кадр Android"></figure>
<figure><figcaption>TS-Conf · FT812</figcaption><img id="b" alt="Кадр порта"></figure></div>
<section><button id="prev" title="Стрелка влево">←</button><button id="play">Пуск</button><button id="next" title="Стрелка вправо">→</button>
<input type="range" min="0" value="0" id="range" aria-label="Кадр"><output id="position"></output></section>
<p id="location"></p><small>Стрелки для шага на кадр. Пробел для паузы. У вступления восемь контрольных экранов по одной секунде. У игровых сцен сохранены интервалы записи. Разница RGB показана без усиления.</small>
<footer><span>TurboSound · Заставка</span><audio controls preload="none" src="../ay_0.wav"></audio><span>У театра</span><audio controls preload="none" src="../ay_7.wav"></audio></footer>
<p>Звук включается отдельно. Это 15-секундные примеры синтеза по регистрам AY без синхронизации с записью.</p>
<small>SHA-256 образа @@HASH@@</small>
<script>
const data=@@DATA@@, el=id=>document.getElementById(id);
let timer,playing=false,group,index=0;
function show(i){
 index=Math.max(0,Math.min(i,group.length-1));
 const lang=el("lang").value,[a,b,t,n,err,x]=group[index];
 el("a").src="../../../assets/reference/android_R8/"+lang+"/"+a;el("b").src=lang+"/"+b;
 el("range").value=index;
 el("position").textContent=(index+1)+" / "+group.length+" · "+(t/1000000).toFixed(3)+" с";
 el("metrics").textContent="Различаются "+n.toLocaleString("ru")+" пикс. · Средняя ошибка RGB "+err.toFixed(2)+(x===null?"":" · Сдвиг "+x+" пикс.");
 el("location").textContent=a+"   ↔   "+b;
}
function stop(){playing=false;clearTimeout(timer);el("play").textContent="Пуск"}
function step(n){stop();show(index+n)}
function reset(){stop();group=data[el("lang").value][el("clip").value];el("range").max=group.length-1;show(0)}
function toggle(){
 if(playing)return stop();
 if(index===group.length-1)show(0);
 playing=true;el("play").textContent="Пауза";
 const origin=performance.now()-group[index][2]/1000;
 function wait(){
   if(index===group.length-1)return stop();
   timer=setTimeout(()=>{show(index+1);wait()},Math.max(1,origin+group[index+1][2]/1000-performance.now()));
 }wait()
}
el("lang").onchange=el("clip").onchange=reset;el("prev").onclick=()=>step(-1);el("next").onclick=()=>step(1);
el("range").oninput=e=>{stop();show(+e.target.value)};el("play").onclick=toggle;
el("difference").onchange=e=>el("deck").classList.toggle("diff",e.target.checked);
document.onkeydown=e=>{
 if(["SELECT","AUDIO"].includes(e.target.tagName))return;
 if(e.code==="Space"){e.preventDefault();toggle()}
 if(e.code==="ArrowLeft"||e.code==="ArrowRight"){e.preventDefault();step(e.code==="ArrowLeft"?-1:1)}
};reset()
</script></html>"""
if __name__=='__main__':
    build()
