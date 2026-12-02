"""
Knowledge Graph de JoJo's Bizarre Adventure (Partes 1 a 6) — NÚCLEO

Arquivos do projeto:
    jojo_kg.py        esquema + classe KnowledgeGraph (validação, consultas, genealogia, JSON)
    visualizacao.py   geração do HTML (PyVis) — mixin usado pela KnowledgeGraph
    cli.py            shell interativo, demo e linha de comando

Dependências: networkx, pyvis
    pip install networkx pyvis

Uso rápido (pela CLI):
    python cli.py                      # shell interativo (consultas ao vivo)
    python cli.py --demo               # roda consultas de exemplo
    python cli.py --html grafo.html    # gera a visualização PyVis
    python jojo_kg.py ...              # continua funcionando (atalho para o cli.py)

Uso como biblioteca:
    from jojo_kg import KnowledgeGraph
    kg = KnowledgeGraph.importar_json("dados_jojo.json")

Os dados ficam em dados_jojo.json (nós e arestas). Estes arquivos só têm código.
"""
import json
import re
import unicodedata
from collections import deque

import networkx as nx

from visualizacao import VisualizacaoMixin

# ----------------------------------------------------------------------------
# ESQUEMA (tipos de nó e relações permitidos)
# ----------------------------------------------------------------------------
# Obs.: a propriedade se chama "especie" porque "tipo" é reservado ao tipo do nó.
TIPOS_NO = {
    "Parte":          {"nome": str, "numero": int, "ano_historia": int},
    "Personagem":     {"nome": str, "especie": list},
    "Stand":          {"nome": str, "poder": str},
    "Outros Poderes": {"nome": str},
}

PAPEIS = {"Protagonista", "Aliado", "Vilao Principal", "Vilao Secundario"}
PRESENCAS = {"ativa", "flashback"}
VINCULOS = {"biologico", "corpo", "ilegitimo", "adotivo"}

# props: nome -> ("enum", valores) | ("int", (min, max))
RELACOES = {
    "PROTAGONISTA_DE": {"origem": {"Personagem"}, "destino": {"Parte"}, "props": {}},
    "APARECE_EM": {"origem": {"Personagem"}, "destino": {"Parte"},
                   "props": {"papel": ("enum", PAPEIS), "presenca": ("enum", PRESENCAS)}},
    "SUCEDE": {"origem": {"Parte"}, "destino": {"Parte"}, "props": {}},   # parte_N SUCEDE parte_N-1
    "PAI_DE": {"origem": {"Personagem"}, "destino": {"Personagem"},
               "props": {"tipo_vinculo": ("enum", VINCULOS)}},
    "MAE_DE": {"origem": {"Personagem"}, "destino": {"Personagem"}, "props": {}},
    "CONJUGE_DE": {"origem": {"Personagem"}, "destino": {"Personagem"}, "props": {}},  # simétrica
    "USUARIO_DE": {"origem": {"Personagem"}, "destino": {"Stand", "Outros Poderes"},
                   "props": {"desde_parte": ("int", (1, 6))}},
    "EVOLUI": {"origem": {"Stand"}, "destino": {"Stand"}, "props": {}},   # original -> evoluída
}

ID_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
RESERVADAS = {"id", "tipo", "stands", "poderes"}   # nomes usados pelo próprio código


class GrafoError(ValueError):
    """Erro de validação do grafo."""


def _norm(s):
    """minúsculas e sem acento, para buscas."""
    s = unicodedata.normalize("NFKD", str(s))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


# ----------------------------------------------------------------------------
# CLASSE PRINCIPAL
# ----------------------------------------------------------------------------
class KnowledgeGraph(VisualizacaoMixin):
    def __init__(self):
        self.g = nx.MultiDiGraph()
        self._chaves_derivadas = set()   # atributos gerados pelo código (não vão para o JSON)
        self.avisos = []

    # ------------------------------------------------------------ validação
    @staticmethod
    def _validar_no(id_, tipo, props):
        erros = []
        if not isinstance(id_, str) or not ID_RE.match(id_):
            erros.append(f"id inválido '{id_}': use minúsculas, sem acento, com underscore")
        if tipo not in TIPOS_NO:
            erros.append(f"[{id_}] tipo de nó não permitido: '{tipo}' (permitidos: {', '.join(TIPOS_NO)})")
            return erros
        for k in props:
            if k in RESERVADAS or k.startswith("usa_"):
                erros.append(f"[{id_}] propriedade reservada: '{k}'")
        for nome, t in TIPOS_NO[tipo].items():
            if nome not in props:
                erros.append(f"[{id_}] propriedade obrigatória ausente: '{nome}' ({tipo})")
                continue
            v = props[nome]
            if t is int:
                ok = isinstance(v, int) and not isinstance(v, bool)
            elif t is list:
                ok = isinstance(v, list) and len(v) > 0 and all(isinstance(x, str) and x.strip() for x in v)
            else:
                ok = isinstance(v, str) and v.strip() != ""
            if not ok:
                erros.append(f"[{id_}] propriedade '{nome}' inválida (esperado {t.__name__} não vazio): {v!r}")
        if tipo == "Parte" and isinstance(props.get("numero"), int) and not 1 <= props["numero"] <= 6:
            erros.append(f"[{id_}] numero da Parte deve estar entre 1 e 6")
        if tipo == "Personagem" and isinstance(props.get("especie"), list):
            for e in props["especie"]:
                if isinstance(e, str) and _norm(e).startswith("usuario"):
                    erros.append(f"[{id_}] especie '{e}' não é espécie: isso vem da relação USUARIO_DE")
        return erros

    def _validar_relacao(self, origem, relacao, destino, props):
        erros = []
        regra = RELACOES.get(relacao)
        if regra is None:
            return [f"relação desconhecida: '{relacao}' (permitidas: {', '.join(RELACOES)})"]
        for no in (origem, destino):
            if no not in self.g:
                erros.append(f"{relacao}: nó inexistente '{no}'")
        if erros:
            return erros
        if origem == destino:
            erros.append(f"{relacao}: origem e destino não podem ser o mesmo nó ({origem})")
        to, td = self.g.nodes[origem]["tipo"], self.g.nodes[destino]["tipo"]
        if to not in regra["origem"]:
            erros.append(f"{relacao}: origem '{origem}' é {to}, esperado {' ou '.join(sorted(regra['origem']))}")
        if td not in regra["destino"]:
            erros.append(f"{relacao}: destino '{destino}' é {td}, esperado {' ou '.join(sorted(regra['destino']))}")
        for nome, (kind, spec) in regra["props"].items():
            if nome not in props:
                erros.append(f"{relacao} {origem}->{destino}: propriedade obrigatória ausente '{nome}'")
                continue
            v = props[nome]
            if kind == "enum" and v not in spec:
                erros.append(f"{relacao} {origem}->{destino}: {nome}={v!r} inválido (use {sorted(spec)})")
            if kind == "int" and not (isinstance(v, int) and not isinstance(v, bool) and spec[0] <= v <= spec[1]):
                erros.append(f"{relacao} {origem}->{destino}: {nome}={v!r} deve ser inteiro entre {spec[0]} e {spec[1]}")
        for k in props:
            if k not in regra["props"]:
                erros.append(f"{relacao} {origem}->{destino}: propriedade não prevista '{k}'")
        if not erros:
            if self.g.has_edge(origem, destino, key=relacao):
                erros.append(f"{relacao} {origem}->{destino} já existe")
            if relacao == "CONJUGE_DE" and self.g.has_edge(destino, origem, key=relacao):
                erros.append(f"CONJUGE_DE é simétrica e já está armazenada como {destino}->{origem}")
        return erros

    # ---------------------------------------------------------------- nós
    def add_node(self, id, tipo, **props):
        erros = self._validar_no(id, tipo, props)
        if id in self.g:
            erros.append(f"nó '{id}' já existe")
        if erros:
            raise GrafoError("; ".join(erros))
        dados = dict(props)
        if "especie" in dados:
            dados["especie"] = list(dados["especie"])
        self.g.add_node(id, tipo=tipo, **dados)
        self._recalcular_derivados()
        return id

    def get_node(self, id):
        if id not in self.g:
            return None
        return {"id": id, **self.g.nodes[id]}

    def find_nodes(self, tipo=None, **filtros):
        """Filtra por tipo e propriedades. Valores: igualdade (sem acento/caixa);
        em propriedades-lista (especie) basta conter. Sufixo _contem = substring.
        Ex.: find_nodes("Personagem", especie="vampiro"), find_nodes(nome_contem="jo")."""
        saida = []
        for id_, d in self.g.nodes(data=True):
            if tipo and d["tipo"] != tipo:
                continue
            ok = True
            for chave, val in filtros.items():
                contem = chave.endswith("_contem")
                campo = chave[:-7] if contem else chave
                dado = d.get(campo)
                if dado is None:
                    ok = False
                    break
                itens = dado if isinstance(dado, list) else [dado]
                if contem:
                    ok = any(_norm(val) in _norm(i) for i in itens)
                else:
                    alvo = val if isinstance(val, list) else [val]
                    ok = all(any(_norm(a) == _norm(i) for i in itens) for a in alvo)
                if not ok:
                    break
            if ok:
                saida.append({"id": id_, **d})
        return saida

    def remove_node(self, id, remover_stands_orfaos=False):
        """Remove o nó e todas as relações ligadas a ele.
        Se for Personagem e remover_stands_orfaos=True, remove também os Stands que ficarem sem usuário."""
        if id not in self.g:
            raise GrafoError(f"nó '{id}' não existe")
        candidatos = []
        if remover_stands_orfaos and self.g.nodes[id]["tipo"] == "Personagem":
            candidatos = [v for _, v, k in self.g.out_edges(id, keys=True)
                          if k == "USUARIO_DE" and self.g.nodes[v]["tipo"] == "Stand"]
        n_rel = self.g.degree(id)
        self.g.remove_node(id)
        removidos = [id]
        for s in candidatos:
            sem_usuario = not any(k == "USUARIO_DE" for _, _, k in self.g.in_edges(s, keys=True))
            if s in self.g and sem_usuario:
                n_rel += self.g.degree(s)
                self.g.remove_node(s)
                removidos.append(s)
        self._recalcular_derivados()
        return {"nos_removidos": removidos, "relacoes_removidas": n_rel}

    def remove_tipo(self, tipo):
        """Remove todos os nós de um tipo; as relações ligadas a eles saem junto."""
        ids = [n for n, d in self.g.nodes(data=True) if d["tipo"] == tipo]
        arestas = set()
        for n in ids:
            arestas.update((u, v, k) for u, v, k in self.g.in_edges(n, keys=True))
            arestas.update((u, v, k) for u, v, k in self.g.out_edges(n, keys=True))
        self.g.remove_nodes_from(ids)
        self._recalcular_derivados()
        return {"nos_removidos": len(ids), "relacoes_removidas": len(arestas)}

    # ---------------------------------------------------------- relações
    def add_relation(self, origem, relacao, destino, **props):
        erros = self._validar_relacao(origem, relacao, destino, props)
        if erros:
            raise GrafoError("; ".join(erros))
        self.g.add_edge(origem, destino, key=relacao, relacao=relacao, **props)
        if relacao == "USUARIO_DE":
            self._recalcular_derivados()

    def remove_relation(self, origem, relacao, destino):
        if self.g.has_edge(origem, destino, key=relacao):
            self.g.remove_edge(origem, destino, key=relacao)
        elif relacao == "CONJUGE_DE" and self.g.has_edge(destino, origem, key=relacao):
            self.g.remove_edge(destino, origem, key=relacao)   # simétrica
        else:
            raise GrafoError(f"relação {origem} -[{relacao}]-> {destino} não existe")
        if relacao == "USUARIO_DE":
            self._recalcular_derivados()

    def get_relations(self, origem=None, relacao=None, destino=None):
        saida = []
        for u, v, k, d in self.g.edges(keys=True, data=True):
            if (origem and u != origem) or (destino and v != destino) or (relacao and k != relacao):
                continue
            saida.append({"origem": u, "relacao": k, "destino": v,
                          "propriedades": {a: b for a, b in d.items() if a != "relacao"}})
        return saida

    def add_usuario_com_stand(self, personagem_id, stand_id, desde_parte,
                              stand_nome=None, poder=None, **props_personagem):
        """Regra: ao adicionar um usuário de Stand, o nó do Stand também é criado (se não existir).
        Cria Personagem (se preciso), Stand (se preciso) e a relação USUARIO_DE de forma atômica."""
        criados = []
        try:
            if personagem_id not in self.g:
                self.add_node(personagem_id, "Personagem", **props_personagem)
                criados.append(personagem_id)
            if stand_id not in self.g:
                if not stand_nome or not poder:
                    raise GrafoError(f"Stand '{stand_id}' não existe: informe stand_nome e poder")
                self.add_node(stand_id, "Stand", nome=stand_nome, poder=poder)
                criados.append(stand_id)
            self.add_relation(personagem_id, "USUARIO_DE", stand_id, desde_parte=desde_parte)
        except GrafoError:
            for n in criados:
                if n in self.g:
                    self.g.remove_node(n)
            self._recalcular_derivados()
            raise

    def neighbors(self, id, relacao=None, direcao="ambas"):
        """Vizinhos com a relação. direcao: 'saida', 'entrada' ou 'ambas'."""
        if id not in self.g:
            raise GrafoError(f"nó '{id}' não existe")
        saida = []
        if direcao in ("saida", "ambas"):
            for _, v, k, d in self.g.out_edges(id, keys=True, data=True):
                if relacao in (None, k):
                    saida.append({"id": v, "relacao": k, "direcao": "saida",
                                  "propriedades": {a: b for a, b in d.items() if a != "relacao"}})
        if direcao in ("entrada", "ambas"):
            for u, _, k, d in self.g.in_edges(id, keys=True, data=True):
                if relacao in (None, k):
                    saida.append({"id": u, "relacao": k, "direcao": "entrada",
                                  "propriedades": {a: b for a, b in d.items() if a != "relacao"}})
        return saida

    # --------------------------------------------------- análise do grafo
    def caminho(self, origem, destino, excluir_relacoes=(), detalhar=False):
        """Menor caminho no grafo NÃO direcionado. excluir_relacoes ignora relações
        (ex.: ('APARECE_EM',) evita atalhos pelos nós de Parte). Retorna lista de ids ou None."""
        for n in (origem, destino):
            if n not in self.g:
                raise GrafoError(f"nó '{n}' não existe")
        h = nx.Graph()
        h.add_nodes_from(self.g.nodes)
        for u, v, k in self.g.edges(keys=True):
            if k not in excluir_relacoes:
                h.add_edge(u, v)
        try:
            ids = nx.shortest_path(h, origem, destino)
        except nx.NetworkXNoPath:
            return None
        if not detalhar:
            return ids
        passos = []
        for a, b in zip(ids, ids[1:]):
            for k in self.g.get_edge_data(a, b, default={}):
                if k not in excluir_relacoes:
                    passos.append(f"{a} -[{k}]-> {b}")
            for k in self.g.get_edge_data(b, a, default={}):
                if k not in excluir_relacoes:
                    passos.append(f"{a} <-[{k}]- {b}")
        return passos

    def mais_conectados(self, n=10, tipo=None):
        """Nós com maior grau (entrada + saída). Retorna [(id, nome, grau)]."""
        lista = [(i, d["nome"], self.g.degree(i)) for i, d in self.g.nodes(data=True)
                 if tipo in (None, d["tipo"])]
        return sorted(lista, key=lambda x: (-x[2], x[0]))[:n]

    def contar_por_tipo(self):
        c = {}
        for _, d in self.g.nodes(data=True):
            c[d["tipo"]] = c.get(d["tipo"], 0) + 1
        return c

    def contar_por_relacao(self):
        c = {}
        for _, _, k in self.g.edges(keys=True):
            c[k] = c.get(k, 0) + 1
        return c

    def resumo(self):
        return {"nos": self.g.number_of_nodes(), "arestas": self.g.number_of_edges(),
                "nos_por_tipo": self.contar_por_tipo(), "arestas_por_relacao": self.contar_por_relacao()}

    # ------------------------------------- consultas por poder / relação
    def usuarios_de(self, alvo, incluir_evolucoes=False):
        """Personagens ligados por USUARIO_DE a um Stand ou Outros Poderes (ex.: 'hamon')."""
        if alvo not in self.g:
            raise GrafoError(f"nó '{alvo}' não existe")
        alvos = {alvo}
        if incluir_evolucoes:
            alvos |= set(self.evolucoes(alvo))
        users = {u for a in alvos for u, _, k in self.g.in_edges(a, keys=True) if k == "USUARIO_DE"}
        return sorted(users)

    def contar_usuarios(self, alvo, incluir_evolucoes=False):
        return len(self.usuarios_de(alvo, incluir_evolucoes))

    def contar_usuarios_de_stand(self):
        """Quantos personagens distintos usam algum Stand."""
        return len({u for u, v, k in self.g.edges(keys=True)
                    if k == "USUARIO_DE" and self.g.nodes[v]["tipo"] == "Stand"})

    def stands_de(self, personagem):
        return [v for _, v, k in self.g.out_edges(personagem, keys=True)
                if k == "USUARIO_DE" and self.g.nodes[v]["tipo"] == "Stand"]

    def poderes_de(self, personagem):
        return [v for _, v, k in self.g.out_edges(personagem, keys=True)
                if k == "USUARIO_DE" and self.g.nodes[v]["tipo"] == "Outros Poderes"]

    def evolucoes(self, stand):
        """Formas evoluídas (em cadeia) de um Stand."""
        vistos, fila = [], deque([stand])
        while fila:
            atual = fila.popleft()
            for _, v, k in self.g.out_edges(atual, keys=True):
                if k == "EVOLUI" and v not in vistos:
                    vistos.append(v)
                    fila.append(v)
        return vistos

    def forma_original(self, stand):
        atual = stand
        while True:
            pred = [u for u, _, k in self.g.in_edges(atual, keys=True) if k == "EVOLUI"]
            if not pred:
                return atual
            atual = pred[0]

    def personagens_da_parte(self, numero, papel=None, presenca=None):
        parte = f"parte_{numero}"
        out = []
        for u, _, k, d in self.g.in_edges(parte, keys=True, data=True):
            if k == "APARECE_EM" and papel in (None, d["papel"]) and presenca in (None, d["presenca"]):
                out.append(u)
        return sorted(out)

    def partes_do_personagem(self, personagem):
        return sorted(v for _, v, k in self.g.out_edges(personagem, keys=True) if k == "APARECE_EM")

    def stands_da_parte(self, numero):
        """Stands cujo uso começa na parte indicada (desde_parte)."""
        return sorted({v for _, v, k, d in self.g.edges(keys=True, data=True)
                       if k == "USUARIO_DE" and d["desde_parte"] == numero and self.g.nodes[v]["tipo"] == "Stand"})

    # ------------------------------------------- parentescos DERIVADOS
    # Nada disso é gravado: tudo vem de PAI_DE e MAE_DE.
    def _pais(self, id):
        return {u for u, _, k in self.g.in_edges(id, keys=True) if k in ("PAI_DE", "MAE_DE")}

    def _filhos(self, id):
        return {v for _, v, k in self.g.out_edges(id, keys=True) if k in ("PAI_DE", "MAE_DE")}

    def pais(self, id):
        return sorted(self._pais(id))

    def filhos(self, id):
        return sorted(self._filhos(id))

    def conjuges(self, id):
        return sorted({v for _, v, k in self.g.out_edges(id, keys=True) if k == "CONJUGE_DE"} |
                      {u for u, _, k in self.g.in_edges(id, keys=True) if k == "CONJUGE_DE"})

    def avos(self, id):
        return sorted({a for p in self._pais(id) for a in self._pais(p)})

    def netos(self, id):
        return sorted({n for f in self._filhos(id) for n in self._filhos(f)})

    def ancestrais(self, id):
        """[(ancestral, geracoes_acima)] ordenado por geração."""
        return self._percorrer(id, self._pais)

    def descendentes(self, id):
        return self._percorrer(id, self._filhos)

    @staticmethod
    def _percorrer(id, vizinhos):
        vistos, fila, saida = {id}, deque([(id, 0)]), []
        while fila:
            atual, nivel = fila.popleft()
            for n in vizinhos(atual):
                if n not in vistos:
                    vistos.add(n)
                    saida.append((n, nivel + 1))
                    fila.append((n, nivel + 1))
        return sorted(saida, key=lambda x: (x[1], x[0]))

    def irmaos(self, id):
        """[{id, tipo: 'irmao'|'meio-irmao', pais_em_comum}]. Meio-irmão = conjuntos de pais diferentes."""
        meus = self._pais(id)
        candidatos = {s for p in meus for s in self._filhos(p)} - {id}
        saida = []
        for s in sorted(candidatos):
            outros = self._pais(s)
            saida.append({"id": s, "tipo": "irmao" if outros == meus else "meio-irmao",
                          "pais_em_comum": sorted(meus & outros)})
        return saida

    def tios(self, id):
        """[{id, tipo: 'tio'|'meio-tio'}] = irmãos (inteiros ou meios) dos pais."""
        res = {}
        for p in self._pais(id):
            for ir in self.irmaos(p):
                tipo = "tio" if ir["tipo"] == "irmao" else "meio-tio"
                if res.get(ir["id"]) != "tio":
                    res[ir["id"]] = tipo
        return [{"id": k, "tipo": v} for k, v in sorted(res.items())]

    def sobrinhos(self, id):
        res = {}
        for ir in self.irmaos(id):
            for f in self._filhos(ir["id"]):
                tipo = "sobrinho" if ir["tipo"] == "irmao" else "meio-sobrinho"
                if res.get(f) != "sobrinho":
                    res[f] = tipo
        return [{"id": k, "tipo": v} for k, v in sorted(res.items())]

    def parentesco(self, a, b):
        """O que A é de B (calculado). Ex.: parentesco('josuke_higashikata','jotaro_kujo') -> 'meio-tio'."""
        for n in (a, b):
            if n not in self.g:
                raise GrafoError(f"nó '{n}' não existe")
        if a == b:
            return None
        if self.g.has_edge(a, b, key="PAI_DE"):
            return f"pai ({self.g.edges[a, b, 'PAI_DE']['tipo_vinculo']})"
        if self.g.has_edge(a, b, key="MAE_DE"):
            return "mae"
        if b in self._filhos(a):
            return "genitor"
        if a in self._filhos(b):
            return "filho(a)"
        if b in self.conjuges(a):
            return "conjuge"
        for ir in self.irmaos(a):
            if ir["id"] == b:
                return ir["tipo"]
        if b in self.netos(a):
            return "avo(o)"
        if a in self.netos(b):
            return "neto(a)"
        for t in self.tios(b):
            if t["id"] == a:
                return t["tipo"]
        for s in self.sobrinhos(b):
            if s["id"] == a:
                return s["tipo"]
        for anc, g in self.ancestrais(b):
            if anc == a:
                return f"ancestral ({g} geracoes acima)"
        for des, g in self.descendentes(b):
            if des == a:
                return f"descendente ({g} geracoes abaixo)"
        return None

    # --------------------------------------- atributos derivados (carga)
    def _recalcular_derivados(self):
        """Gera atributos de conveniência a partir das arestas USUARIO_DE (nunca vão para o JSON):
        stands, poderes, usa_stand e usa_<poder> (ex.: usa_hamon, usa_vampirismo)."""
        for n in self.g.nodes:
            for chave in self._chaves_derivadas:
                self.g.nodes[n].pop(chave, None)
        poderes = [n for n, d in self.g.nodes(data=True) if d["tipo"] == "Outros Poderes"]
        self._chaves_derivadas = {"stands", "poderes", "usa_stand"} | {f"usa_{p}" for p in poderes}
        for n, d in self.g.nodes(data=True):
            if d["tipo"] != "Personagem":
                continue
            stands, outros = self.stands_de(n), self.poderes_de(n)
            d["stands"], d["poderes"], d["usa_stand"] = stands, outros, bool(stands)
            for p in poderes:
                d[f"usa_{p}"] = p in outros

    # -------------------------------------------------- validação global
    def validar(self):
        """Avisos de qualidade (não impedem o uso)."""
        av = []
        for n, d in self.g.nodes(data=True):
            if d["tipo"] == "Stand" and not self.usuarios_de(n):
                av.append(f"Stand sem usuário: {n}")
            if d["tipo"] == "Personagem" and not self.partes_do_personagem(n):
                av.append(f"Personagem sem APARECE_EM: {n}")
            if self.g.degree(n) == 0:
                av.append(f"nó isolado: {n}")
        for i in range(1, 7):
            if not any(k == "PROTAGONISTA_DE" for _, _, k in self.g.in_edges(f"parte_{i}", keys=True)):
                av.append(f"parte_{i} sem PROTAGONISTA_DE")
        return av

    # ------------------------------------------------------- JSON (E/S)
    def exportar_json(self, caminho_arquivo):
        nos = []
        for n, d in self.g.nodes(data=True):
            item = {"id": n, "tipo": d["tipo"]}
            item.update({k: v for k, v in d.items() if k != "tipo" and k not in self._chaves_derivadas})
            nos.append(item)
        arestas = [{"origem": u, "relacao": k, "destino": v,
                    "propriedades": {a: b for a, b in d.items() if a != "relacao"}}
                   for u, v, k, d in self.g.edges(keys=True, data=True)]
        with open(caminho_arquivo, "w", encoding="utf-8") as f:
            json.dump({"nos": nos, "arestas": arestas}, f, ensure_ascii=False, indent=2)

    @classmethod
    def importar_json(cls, caminho_arquivo):
        """Carrega e VALIDA o JSON (tipos, origem/destino, propriedades obrigatórias, especie lista).
        Junta todos os erros e levanta GrafoError no final."""
        with open(caminho_arquivo, encoding="utf-8") as f:
            dados = json.load(f)
        kg, erros = cls(), []
        for item in dados.get("nos", []):
            item = dict(item)
            id_, tipo = item.pop("id", None), item.pop("tipo", None)
            try:
                kg.add_node(id_, tipo, **item)
            except GrafoError as e:
                erros.append(str(e))
        for a in dados.get("arestas", []):
            try:
                kg.add_relation(a["origem"], a["relacao"], a["destino"], **a.get("propriedades", {}))
            except (GrafoError, KeyError) as e:
                erros.append(f"aresta {a}: {e}")
        if erros:
            raise GrafoError(f"{len(erros)} erro(s) na carga:\n  - " + "\n  - ".join(erros))
        kg._recalcular_derivados()
        kg.avisos = kg.validar()
        return kg


if __name__ == "__main__":
    from cli import main
    main()
