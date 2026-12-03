"""
Visualização do Knowledge Graph de JoJo (HTML interativo via PyVis).

Este módulo não importa os outros: VisualizacaoMixin só usa self.g (grafo networkx) e
self.partes_do_personagem(), que vêm da KnowledgeGraph (jojo_kg.py). O pyvis é importado
dentro de visualizar(), então continua sendo dependência opcional.
"""
import json
import math

# ----------------------------------------------------------------------------
# ESTILO (cores, formas, tamanhos, rótulos)
# ----------------------------------------------------------------------------
COR_NO = {"Parte": "#f1c40f", "Personagem": "#3498db", "Stand": "#e74c3c", "Outros Poderes": "#2ecc71"}
FORMA_NO = {"Parte": "star", "Personagem": "dot", "Stand": "diamond", "Outros Poderes": "triangle"}
TAM_NO = {"Parte": 35, "Personagem": 16, "Stand": 14, "Outros Poderes": 22}
# cor = Parte "dona" do nó (1ª aparição / início do uso); forma = tipo do nó
PARTE_COR = {1: "#e67e22", 2: "#2ecc71", 3: "#3498db", 4: "#e84393", 5: "#f1c40f", 6: "#1abc9c"}
COR_NEUTRA = "#bdc3c7"
COR_PODER = {"hamon": "#f9e04b", "vampirismo": "#e74c3c"}   # demais Outros Poderes ficam neutros
FATOR_STAND = 0.62   # Stand = mesma cor da Parte, só que mais escura
FAMILIA = ("PAI_DE", "MAE_DE", "CONJUGE_DE")
ROTULO_ARESTA = {"MAE_DE": "mãe", "CONJUGE_DE": "cônjuge", "EVOLUI": "evolui", "SUCEDE": "sucede"}
COR_ARESTA = {"PROTAGONISTA_DE": "#f1c40f", "APARECE_EM": "#7f8c8d", "SUCEDE": "#ecf0f1",
              "PAI_DE": "#e67e22", "MAE_DE": "#e84393", "CONJUGE_DE": "#fd79a8",
              "USUARIO_DE": "#e74c3c", "EVOLUI": "#9b59b6"}


def _escurecer(hex_cor, fator):
    """'#rrggbb' multiplicado por fator (0-1): mesma cor, mais escura."""
    r, g, b = (int(hex_cor[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * fator), int(g * fator), int(b * fator))


# ----------------------------------------------------------------------------
# MIXIN
# ----------------------------------------------------------------------------
class VisualizacaoMixin:
    """Métodos de visualização da KnowledgeGraph."""

    def _parte_dona(self, n):
        """Parte usada para colorir: Parte -> ela mesma; Personagem -> 1ª aparição;
        Stand -> menor desde_parte entre seus usuários; Outros Poderes -> None (neutro)."""
        d = self.g.nodes[n]
        if d["tipo"] == "Parte":
            return d["numero"]
        if d["tipo"] == "Personagem":
            ps = [int(p.split("_")[1]) for p in self.partes_do_personagem(n)]
            return min(ps) if ps else None
        if d["tipo"] == "Stand":
            ds = [x["desde_parte"] for _, _, k, x in self.g.in_edges(n, keys=True, data=True) if k == "USUARIO_DE"]
            return min(ds) if ds else None
        return None

    def _geracoes(self, ids):
        """Nível de geração (0 = raiz) para a árvore genealógica; cônjuges ficam no mesmo nível."""
        nivel = {n: 0 for n in ids}
        casais = [(u, v) for u, v, k in self.g.edges(keys=True) if k == "CONJUGE_DE" and u in nivel and v in nivel]
        for _ in range(len(ids) + 1):
            mudou = False
            for n in ids:
                for p in self._pais(n):
                    if p in nivel and nivel[n] < nivel[p] + 1:
                        nivel[n], mudou = nivel[p] + 1, True
            for u, v in casais:
                m = max(nivel[u], nivel[v])
                if nivel[u] != m or nivel[v] != m:
                    nivel[u] = nivel[v] = m
                    mudou = True
            if not mudou:
                break
        return nivel

    def _protagonista(self, n):
        return self.g.nodes[n]["tipo"] == "Personagem" and any(
            k == "PROTAGONISTA_DE" for _, _, k in self.g.out_edges(n, keys=True))

    def _cruza_partes(self, u, v, k):
        """True se a aresta liga nós 'donos' de Partes diferentes (ex.: Jotaro -> Parte 4,
        Dio -> Giorno). Essas ligações são as que atravessam o meio do grafo."""
        if k == "SUCEDE":
            return False
        if k == "APARECE_EM":
            return self._parte_dona(u) != self.g.nodes[v]["numero"]
        pu, pv = self._parte_dona(u), self._parte_dona(v)
        return pu is not None and pv is not None and pu != pv

    def _posicoes_orbitais(self, ids, espacamento):
        """Posição inicial: cada Parte fixa em linha (y=0). Protagonista num anel curto colado à Parte,
        demais Personagens num anel médio e Stands num anel externo. A física refina depois.
        Outros Poderes ficam acima de tudo, na média de seus usuários."""
        ids = list(ids)
        x_col = {p: (p - 3.5) * espacamento for p in range(1, 7)}
        pos, ang, raio1, raio2 = {}, {}, {}, {}
        for p in range(1, 7):
            todos = [n for n in ids if self.g.nodes[n]["tipo"] == "Personagem" and self._parte_dona(n) == p]
            prot = [c for c in todos if self._protagonista(c)]
            chars = [c for c in todos if c not in prot]
            r1 = max(320, len(chars) * 75 / (2 * math.pi))
            raio1[p] = r1
            for i, c in enumerate(prot):
                a = math.pi / 2 + 2 * math.pi * i / len(prot)
                ang[c] = a
                pos[c] = {"x": x_col[p] + 130 * math.cos(a), "y": 130 * math.sin(a)}
            for i, c in enumerate(chars):
                a = 2 * math.pi * i / len(chars)
                ang[c] = a
                pos[c] = {"x": x_col[p] + r1 * math.cos(a), "y": r1 * math.sin(a)}
            if f"parte_{p}" in ids:
                pos[f"parte_{p}"] = {"x": x_col[p], "y": 0}
        for p in range(1, 7):
            stands = [n for n in ids if self.g.nodes[n]["tipo"] == "Stand" and self._parte_dona(n) == p]

            def chave(st):
                angs = [ang[u] for u in self.usuarios_de(st) if u in ang]
                return min(angs) if angs else 0

            r2 = max(raio1[p] + 230, len(stands) * 70 / (2 * math.pi))
            raio2[p] = r2
            for i, st in enumerate(sorted(stands, key=chave)):
                a = 2 * math.pi * i / len(stands)
                pos[st] = {"x": x_col[p] + r2 * math.cos(a), "y": r2 * math.sin(a)}
        topo = -(max(raio2.values()) + 300)
        for n in (n for n in ids if self.g.nodes[n]["tipo"] == "Outros Poderes"):
            us = [pos[u] for u in self.usuarios_de(n) if u in pos]
            pos[n] = {"x": sum(u["x"] for u in us) / len(us) if us else 0, "y": topo}
        return pos

    def visualizar(self, arquivo="grafo_jojo.html", relacoes=None, mostrar_aparece_em=True, altura="900px",
                   partes_em_linha=True, espacamento=1500, colorir_por="parte", layout="orbital",
                   ocultar_isolados=False, painel=True, ocultar_cruzadas=True):
        """Gera HTML interativo (PyVis).
        colorir_por: 'parte' (cor = Parte do personagem/Stand; forma = tipo) ou 'tipo'.
        layout: 'orbital' (padrão): Partes fixas em linha; Personagens e Stands de cada Parte
                    ficam em anéis ao redor dela e a física ajusta o resto;
                'livre': física do PyVis (Partes fixas em linha se partes_em_linha=True);
                'familia': árvore genealógica por gerações (só PAI_DE/MAE_DE/CONJUGE_DE).
        ocultar_cruzadas: esconde (e tira da física) as ligações entre Partes diferentes; elas
            aparecem ao clicar no nó ou marcando as caixas no painel (uma para as ligações
            familiares, outra para as demais). Parentescos entre Partes são desenhados como arcos.
        Protagonistas aparecem como hexágonos com borda dourada.
        painel: injeta painel com busca, legenda e caixas para ligar/desligar relações e tipos de nó.
        Tracejada = personagem em flashback na Parte."""
        from pyvis.network import Network
        if layout == "familia":
            relacoes, ocultar_isolados, partes_em_linha, painel = list(FAMILIA), True, False, False
        arestas = [(u, v, k, d) for u, v, k, d in self.g.edges(keys=True, data=True)
                   if relacoes is None or k in relacoes]
        usados = {x for u, v, _, _ in arestas for x in (u, v)}
        niveis = self._geracoes([n for n in self.g.nodes if n in usados]) if layout == "familia" else {}

        net = Network(height=altura, width="100%", directed=True, bgcolor="#14142b",
                      font_color="#ecf0f1", cdn_resources="in_line")
        opcoes = {
            "nodes": {"borderWidth": 2, "font": {"size": 15, "strokeWidth": 4, "strokeColor": "#14142b"}},
            "edges": {"smooth": {"type": "continuous"}, "arrows": {"to": {"scaleFactor": 0.45}},
                      "font": {"size": 11, "color": "#dfe6e9", "strokeWidth": 3, "strokeColor": "#14142b", "align": "middle"},
                      "selectionWidth": 2},
            "interaction": {"hover": True, "tooltipDelay": 80, "navigationButtons": True, "keyboard": True,
                            "hideEdgesOnDrag": True},
        }
        if layout == "familia":
            opcoes["layout"] = {"hierarchical": {"enabled": True, "direction": "UD", "levelSeparation": 170,
                                                 "nodeSpacing": 190, "treeSpacing": 220}}
            opcoes["physics"] = {"enabled": False}
        else:   # "orbital" e "livre": física ligada
            opcoes["physics"] = {"barnesHut": {"gravitationalConstant": -7000, "centralGravity": 0.0,
                                               "springLength": 140, "springConstant": 0.02,
                                               "damping": 0.5, "avoidOverlap": 0.8},
                                 "stabilization": {"iterations": 300}}
        net.set_options(json.dumps(opcoes))
        pos_tempo = self._posicoes_orbitais([n for n in self.g.nodes if not ocultar_isolados or n in usados],
                                            espacamento) if layout == "orbital" else {}

        ordem = []
        for n in self.g.nodes:
            if n not in ordem:
                ordem.append(n)
                if layout == "familia":   # cônjuges lado a lado evitam arestas cruzando outros nós
                    ordem += [c for c in self.conjuges(n) if c not in ordem]
        for n in ordem:
            d = self.g.nodes[n]
            if ocultar_isolados and n not in usados:
                continue
            parte = self._parte_dona(n)
            cor = COR_NO[d["tipo"]] if colorir_por == "tipo" else PARTE_COR.get(parte, COR_NEUTRA)
            borda = "#ffffff"
            if colorir_por == "parte" and d["tipo"] == "Stand":
                borda = cor                         # contorno na cor original da Parte
                cor = _escurecer(cor, FATOR_STAND)  # miolo mais escuro
            if colorir_por == "parte" and n in COR_PODER:
                cor = COR_PODER[n]
            grau = self.g.degree(n)
            protag = self._protagonista(n)
            tam = {"Parte": 42, "Personagem": 12 + 3 * grau ** 0.5, "Stand": 13 + 2.5 * grau ** 0.5,
                   "Outros Poderes": 20 + 3 * grau ** 0.5}[d["tipo"]]
            forma = FORMA_NO[d["tipo"]]
            if protag:
                forma, tam, borda = "hexagon", tam + 10, "#f1c40f"
            tip = "<br>".join(f"<b>{k}</b>: {v}" for k, v in d.items() if k != "tipo")
            extra = {}
            if layout == "orbital" and n in pos_tempo:
                extra = dict(pos_tempo[n])           # posição inicial em órbita; só a Parte é fixa
                if d["tipo"] == "Parte":
                    extra["fixed"] = True
            if layout == "livre" and partes_em_linha and d["tipo"] == "Parte":
                extra = {"x": (d["numero"] - 3.5) * espacamento, "y": 0, "fixed": True}
            if layout == "familia":
                extra["level"] = niveis[n]
            titulo_tipo = "Protagonista" if protag else d["tipo"]
            net.add_node(n, label=d["nome"], title=f"<b>{titulo_tipo}</b> · grau {grau}<br>{tip}",
                         color={"background": cor, "border": borda,
                                "highlight": {"background": cor, "border": "#f1c40f"}},
                         shape=forma, size=tam, tipo=d["tipo"], borderWidth=4 if protag else 2, **extra)

        presentes, n_fam = [], 0
        for u, v, k, d in arestas:
            if k not in presentes:
                presentes.append(k)
            rotulo = ROTULO_ARESTA.get(k, "")
            if k == "PAI_DE" and layout == "familia":
                rotulo = f"pai ({d['tipo_vinculo']})"
            extras = {a: b for a, b in d.items() if a != "relacao"}
            longe = ocultar_cruzadas and layout != "familia" and self._cruza_partes(u, v, k)
            comp = {"PROTAGONISTA_DE": 90, "USUARIO_DE": 80, "APARECE_EM": 170}.get(k)
            extra_e = {"length": comp} if comp and layout != "familia" else {}
            fam = k in FAMILIA
            if fam and layout != "familia" and self._cruza_partes(u, v, k):
                # parentesco entre Partes: arco com curvatura/lado variados, para as linhas
                # não se sobreporem em cima do mesmo caminho
                n_fam += 1
                extra_e["smooth"] = {"type": "curvedCW" if n_fam % 2 else "curvedCCW",
                                     "roundness": 0.25 + 0.07 * (n_fam % 6)}
            net.add_edge(u, v, label=rotulo, title=f"{k} {extras}", color={"color": COR_ARESTA[k], "opacity": 0.3 if k == "APARECE_EM" else (0.55 if k == "USUARIO_DE" else (0.6 if layout == "orbital" else 1.0))},
                         rel=k, longe=longe, fam=fam, physics=not longe, **extra_e,
                         width=3 if k in FAMILIA else 1.3, dashes=(d.get("presenca") == "flashback"),
                         arrows="to,from" if k == "CONJUGE_DE" else "to")
        # Não usa net.write_html(): ele abre o arquivo sem encoding (no Windows vira cp1252 e
        # quebra com acentos/símbolos). Gera o HTML e grava explicitamente em UTF-8.
        html = net.generate_html(notebook=False)
        with open(arquivo, "w", encoding="utf-8") as f:
            f.write(html)
        if painel:
            self._injetar_painel(arquivo, presentes, mostrar_aparece_em, pos_tempo, layout != "familia",
                                 ocultar_cruzadas)
        return arquivo

    def _injetar_painel(self, arquivo, relacoes, mostrar_aparece_em, pos=None, fisica=False, cruzadas=False):
        dados = {
            "relacoes": [{"id": r, "label": r, "ligada": not (r == "APARECE_EM" and not mostrar_aparece_em)}
                         for r in relacoes],
            "tipos": list(COR_NO),
            "pos": pos or None,
            "fisica": fisica,
            "cruzadas": cruzadas,
        }
        legenda_partes = "".join(
            f'<div><span class="dot" style="background:{PARTE_COR[n]}"></span>Parte {n} · '
            f'{self.g.nodes[f"parte_{n}"]["nome"]}</div>' for n in range(1, 7) if f"parte_{n}" in self.g)
        html = _PAINEL_HTML.replace("__LEG__", legenda_partes).replace("__DATA__", json.dumps(dados))
        with open(arquivo, encoding="utf-8") as f:
            conteudo = f.read()
        conteudo = conteudo.replace("</body>", html + "\n</body>", 1)
        with open(arquivo, "w", encoding="utf-8") as f:
            f.write(conteudo)


_PAINEL_HTML = """
<style>
#jp{position:fixed;top:10px;right:10px;width:250px;max-height:92vh;overflow:auto;background:rgba(20,20,43,.94);
color:#ecf0f1;font:13px/1.4 sans-serif;padding:10px 12px;border-radius:8px;z-index:99;box-shadow:0 2px 12px #000}
#jp h4{margin:10px 0 4px;font-size:12px;letter-spacing:.5px;text-transform:uppercase;color:#f1c40f}
#jp label{display:block;cursor:pointer;margin:2px 0} #jp .dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
#jp input[type=text]{width:100%;box-sizing:border-box;padding:5px;border-radius:4px;border:1px solid #555;background:#0d0d1f;color:#eee}
#jp button{background:#333;color:#eee;border:0;border-radius:4px;cursor:pointer;padding:4px 8px}
#jp-min{float:right}
</style>
<div id="jp"><b>JoJo · Knowledge Graph</b><button id="jp-min">☰</button>
<div id="jp-body" style="display:none">
<h4>Buscar nó</h4><input type="text" id="jp-q" placeholder="nome + Enter">
<h4>Cor = Parte</h4>__LEG__
<div style="margin-top:4px;color:#bdc3c7">Stand = cor da Parte, mais escura<br>Hamon amarelo · Vampirismo vermelho · outros poderes cinza<br>tracejada = flashback<br>
★ Parte &nbsp;● Personagem &nbsp;⬢ Protagonista &nbsp;◆ Stand &nbsp;▲ Outros Poderes<br>tamanho = nº de conexões</div>
<h4>Layout</h4>
<label><input type="checkbox" id="jp-fis"> Física (nós soltos reagem)</label>
<label><input type="checkbox" id="jp-cruz"> Ligações entre Partes (exceto família)</label>
<label><input type="checkbox" id="jp-cruzf"> Parentescos entre Partes</label>
<button id="jp-reset" style="margin-top:4px">Reorganizar</button>
<div style="color:#bdc3c7;margin-top:3px">só as Partes são fixas; arraste os demais nós.<br>Clique num nó para ver as ligações dele com outras Partes</div>
<h4>Relações</h4><div id="jp-rel"></div>
<h4>Tipos de nó</h4><div id="jp-tipo"></div>
</div></div>
<script>
(function(){
  var D = __DATA__, relOn = {}, tipoOn = {}, foco = {}, cruz = !D.cruzadas, cruzF = !D.cruzadas;
  D.relacoes.forEach(function(r){ relOn[r.id] = r.ligada; });
  D.tipos.forEach(function(t){ tipoOn[t] = true; });
  function aplicar(){
    var oculto = {};
    nodes.update(nodes.get().map(function(n){ oculto[n.id] = !tipoOn[n.tipo]; return {id:n.id, hidden:oculto[n.id]}; }));
    edges.update(edges.get().map(function(e){
      return {id:e.id, hidden: !relOn[e.rel] || oculto[e.from] || oculto[e.to] ||
        (e.longe && !(e.fam ? cruzF : cruz) && !foco[e.from] && !foco[e.to])}; }));
  }
  function caixas(id, itens, estado){
    var el = document.getElementById(id);
    itens.forEach(function(it){
      var l = document.createElement('label'), c = document.createElement('input');
      c.type = 'checkbox'; c.checked = estado[it.id];
      c.onchange = function(){ estado[it.id] = c.checked; aplicar(); };
      l.appendChild(c); l.appendChild(document.createTextNode(' ' + it.label)); el.appendChild(l);
    });
  }
  caixas('jp-rel', D.relacoes, relOn);
  caixas('jp-tipo', D.tipos.map(function(t){ return {id:t, label:t}; }), tipoOn);
  document.getElementById('jp-q').addEventListener('keydown', function(ev){
    if (ev.key !== 'Enter') return;
    var t = this.value.trim().toLowerCase(); if (!t) return;
    var n = nodes.get().find(function(x){ return (x.label || '').toLowerCase().indexOf(t) >= 0; });
    if (n) { network.selectNodes([n.id]); foco = {}; foco[n.id] = 1; aplicar();
      network.focus(n.id, {scale:1.3, animation:true}); }
  });
  document.getElementById('jp-min').onclick = function(){
    var b = document.getElementById('jp-body'); b.style.display = b.style.display === 'none' ? 'block' : 'none'; };
  var fis = document.getElementById('jp-fis'), rst = document.getElementById('jp-reset');
  fis.checked = D.fisica;
  fis.onchange = function(){ network.setOptions({physics:{enabled:fis.checked}}); };
  if (!D.pos) { rst.style.display = 'none'; }
  rst.onclick = function(){
    Object.keys(D.pos).forEach(function(id){ network.moveNode(id, D.pos[id].x, D.pos[id].y); });
    network.fit({animation:true});
  };
  var cx = document.getElementById('jp-cruz'); cx.checked = cruz;
  cx.onchange = function(){ cruz = cx.checked; aplicar(); };
  var cf = document.getElementById('jp-cruzf'); cf.checked = cruzF;
  cf.onchange = function(){ cruzF = cf.checked; aplicar(); };
  network.on('selectNode', function(p){ foco = {}; p.nodes.forEach(function(i){ foco[i] = 1; }); aplicar(); });
  network.on('deselectNode', function(){ foco = {}; aplicar(); });
  aplicar();
})();
</script>
"""
