"""
Visualização do Knowledge Graph de JoJo (HTML interativo via PyVis).

Este módulo não importa os outros: VisualizacaoMixin só usa self.g (grafo networkx) e
self.partes_do_personagem(), que vêm da KnowledgeGraph (jojo_kg.py). O pyvis é importado
dentro de visualizar(), então continua sendo dependência opcional.
"""
import json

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

    def _posicoes_linha_do_tempo(self, ids, espacamento):
        """Coluna por Parte: Partes em y=0; Personagens (x-190) e Stands (x+190) abaixo;
        Stands alinhados à linha do 1º usuário; Outros Poderes acima, no centro de seus usuários."""
        ids = list(ids)
        x_col = {p: (p - 3.5) * espacamento for p in range(1, 7)}
        pos, passo, y0 = {}, 62, 170
        for p in range(1, 7):
            chars = [n for n in ids if self.g.nodes[n]["tipo"] == "Personagem" and self._parte_dona(n) == p]
            stands = [n for n in ids if self.g.nodes[n]["tipo"] == "Stand" and self._parte_dona(n) == p]
            linha = {c: i for i, c in enumerate(chars)}
            def chave(st):
                rows = [linha[u] for u in self.usuarios_de(st) if u in linha]
                return min(rows) if rows else 10 ** 6
            ultimo = -1
            for st in sorted(stands, key=chave):
                r = max(chave(st) if chave(st) < 10 ** 6 else 0, ultimo + 1)
                ultimo = r
                pos[st] = {"x": x_col[p] + 190, "y": y0 + r * passo}
            for c, i in linha.items():
                pos[c] = {"x": x_col[p] - 190, "y": y0 + i * passo}
            if f"parte_{p}" in ids:
                pos[f"parte_{p}"] = {"x": x_col[p], "y": 0}
        extras = [n for n in ids if self.g.nodes[n]["tipo"] == "Outros Poderes"]
        def centro(n):
            xs = [x_col[self._parte_dona(u)] for u in self.usuarios_de(n) if self._parte_dona(u)]
            return sum(xs) / len(xs) if xs else 0
        ultimo_x = None
        for n in sorted(extras, key=centro):
            x = centro(n)
            if ultimo_x is not None and x < ultimo_x + 260:
                x = ultimo_x + 260
            ultimo_x = x
            pos[n] = {"x": x, "y": -260}
        return pos

    def visualizar(self, arquivo="grafo_jojo.html", relacoes=None, mostrar_aparece_em=True, altura="900px",
                   partes_em_linha=True, espacamento=700, colorir_por="parte", layout="linha_do_tempo",
                   ocultar_isolados=False, painel=True):
        """Gera HTML interativo (PyVis).
        colorir_por: 'parte' (cor = Parte do personagem/Stand; forma = tipo) ou 'tipo'.
        layout: 'linha_do_tempo' (padrão): uma coluna por Parte, em ordem cronológica; personagens à
                    esquerda, Stands à direita (alinhados ao usuário) e Outros Poderes acima;
                'livre': física do PyVis (Partes fixas em linha se partes_em_linha=True);
                'familia': árvore genealógica por gerações (só PAI_DE/MAE_DE/CONJUGE_DE).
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
        elif layout == "linha_do_tempo":
            opcoes["physics"] = {"enabled": False, "barnesHut": {"gravitationalConstant": -2500, "springLength": 110,
                                                                  "springConstant": 0.02, "damping": 0.5,
                                                                  "avoidOverlap": 0.6},
                                 "stabilization": {"enabled": False}}
        else:
            opcoes["physics"] = {"barnesHut": {"gravitationalConstant": -9000, "springLength": 150,
                                               "springConstant": 0.03, "damping": 0.35, "avoidOverlap": 0.2},
                                 "stabilization": {"iterations": 250}}
        net.set_options(json.dumps(opcoes))
        pos_tempo = self._posicoes_linha_do_tempo([n for n in self.g.nodes if not ocultar_isolados or n in usados],
                                                  espacamento) if layout == "linha_do_tempo" else {}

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
            tam = {"Parte": 42, "Personagem": 12 + 3 * grau ** 0.5, "Stand": 13 + 2.5 * grau ** 0.5,
                   "Outros Poderes": 20 + 3 * grau ** 0.5}[d["tipo"]]
            tip = "<br>".join(f"<b>{k}</b>: {v}" for k, v in d.items() if k != "tipo")
            extra = {}
            if layout == "linha_do_tempo" and n in pos_tempo:
                extra = dict(pos_tempo[n])           # posição inicial organizada; só a Parte é fixa
                if d["tipo"] == "Parte":
                    extra["fixed"] = True
            if layout == "livre" and partes_em_linha and d["tipo"] == "Parte":
                extra = {"x": (d["numero"] - 3.5) * espacamento, "y": 0, "fixed": True}
            if layout == "familia":
                extra["level"] = niveis[n]
            net.add_node(n, label=d["nome"], title=f"<b>{d['tipo']}</b> · grau {grau}<br>{tip}",
                         color={"background": cor, "border": borda,
                                "highlight": {"background": cor, "border": "#f1c40f"}},
                         shape=FORMA_NO[d["tipo"]], size=tam, tipo=d["tipo"], **extra)

        presentes = []
        for u, v, k, d in arestas:
            if k not in presentes:
                presentes.append(k)
            rotulo = ROTULO_ARESTA.get(k, "")
            if k == "PAI_DE" and layout == "familia":
                rotulo = f"pai ({d['tipo_vinculo']})"
            extras = {a: b for a, b in d.items() if a != "relacao"}
            net.add_edge(u, v, label=rotulo, title=f"{k} {extras}", color={"color": COR_ARESTA[k], "opacity": 0.3 if k == "APARECE_EM" else (0.55 if k == "USUARIO_DE" else (0.6 if layout == "linha_do_tempo" else 1.0))},
                         rel=k,
                         width=3 if k in FAMILIA else 1.3, dashes=(d.get("presenca") == "flashback"),
                         arrows="to,from" if k == "CONJUGE_DE" else "to")
        # Não usa net.write_html(): ele abre o arquivo sem encoding (no Windows vira cp1252 e
        # quebra com acentos/símbolos). Gera o HTML e grava explicitamente em UTF-8.
        html = net.generate_html(notebook=False)
        with open(arquivo, "w", encoding="utf-8") as f:
            f.write(html)
        if painel:
            self._injetar_painel(arquivo, presentes, mostrar_aparece_em, pos_tempo, layout != "linha_do_tempo")
        return arquivo

    def _injetar_painel(self, arquivo, relacoes, mostrar_aparece_em, pos=None, fisica=False):
        dados = {
            "relacoes": [{"id": r, "label": r, "ligada": not (r == "APARECE_EM" and not mostrar_aparece_em)}
                         for r in relacoes],
            "tipos": list(COR_NO),
            "pos": pos or None,
            "fisica": fisica,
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
★ Parte &nbsp;● Personagem &nbsp;◆ Stand &nbsp;▲ Outros Poderes<br>tamanho = nº de conexões</div>
<h4>Layout</h4>
<label><input type="checkbox" id="jp-fis"> Física (nós soltos reagem)</label>
<button id="jp-reset" style="margin-top:4px">Reorganizar colunas</button>
<div style="color:#bdc3c7;margin-top:3px">só as Partes são fixas; arraste os demais nós</div>
<h4>Relações</h4><div id="jp-rel"></div>
<h4>Tipos de nó</h4><div id="jp-tipo"></div>
</div></div>
<script>
(function(){
  var D = __DATA__, relOn = {}, tipoOn = {};
  D.relacoes.forEach(function(r){ relOn[r.id] = r.ligada; });
  D.tipos.forEach(function(t){ tipoOn[t] = true; });
  function aplicar(){
    var oculto = {};
    nodes.update(nodes.get().map(function(n){ oculto[n.id] = !tipoOn[n.tipo]; return {id:n.id, hidden:oculto[n.id]}; }));
    edges.update(edges.get().map(function(e){
      return {id:e.id, hidden: !relOn[e.rel] || oculto[e.from] || oculto[e.to]}; }));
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
    if (n) { network.selectNodes([n.id]); network.focus(n.id, {scale:1.3, animation:true}); }
  });
  document.getElementById('jp-min').onclick = function(){
    var b = document.getElementById('jp-body'); b.style.display = b.style.display === 'none' ? 'block' : 'none'; };
  var fis = document.getElementById('jp-fis'), rst = document.getElementById('jp-reset');
  fis.checked = D.fisica;
  fis.onchange = function(){ network.setOptions({physics:{enabled:fis.checked}}); };
  if (!D.pos) { rst.style.display = 'none'; }
  rst.onclick = function(){
    fis.checked = false; network.setOptions({physics:{enabled:false}});
    Object.keys(D.pos).forEach(function(id){ network.moveNode(id, D.pos[id].x, D.pos[id].y); });
    network.fit({animation:true});
  };
  aplicar();
})();
</script>
"""
