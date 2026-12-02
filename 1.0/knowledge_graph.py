"""
knowledge_graph.py
==================
Knowledge Graph de JoJo's Bizarre Adventure (Partes 1 a 6).

Classe KnowledgeGraph (NetworkX MultiDiGraph) com:
  * schema (tipos de nó, relações, propriedades obrigatórias/opcionais);
  * CRUD de nós e relações com validação;
  * consultas (vizinhos, caminho, centralidade, genealogia derivada);
  * exportação/importação JSON e visualização HTML (PyVis).

Convenções (ver relatório):
  * IDs: minúsculas, sem acento, com underscore (ex.: star_platinum).
  * "tipo" é reservado ao tipo do nó; por isso o personagem usa "especie".
  * Parentescos derivados (avô, tio, irmão...) NÃO são armazenados:
    são calculados a partir de PAI_DE e MAE_DE.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

import networkx as nx


# --------------------------------------------------------------------------
# Exceções
# --------------------------------------------------------------------------
class KGError(Exception):
    """Erro genérico do grafo (nó inexistente, etc.)."""


class ValidationError(KGError):
    """Violação do schema."""


# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------
ATRIBUTOS_STAND = ("poder", "velocidade", "alcance", "durabilidade", "precisao", "potencial")
VALORES_ATRIBUTO = {"A", "B", "C", "D", "E", "∞", "?"}

TIPOS_NO = {
    "Parte": {
        "obrigatorias": ["nome", "numero", "ano_publicacao", "ano_historia"],
        "opcionais": [],
    },
    "Personagem": {
        "obrigatorias": ["nome", "especie"],
        "opcionais": ["nomes_alternativos"],
    },
    "Stand": {
        "obrigatorias": ["nome", "parte_estreia", *ATRIBUTOS_STAND],
        "opcionais": ["inspiracao", "tipo_inspiracao", "forma_evoluida"],
    },
    "Habilidade": {
        "obrigatorias": ["nome"],
        "opcionais": ["descricao"],
    },
    "Lugar": {
        "obrigatorias": ["nome"],
        "opcionais": ["pais"],
    },
}

RELACOES = {
    "PROTAGONISTA_DE": dict(origem="Personagem", destino="Parte", obrigatorias=[], opcionais=[], simetrica=False),
    "APARECE_EM": dict(origem="Personagem", destino="Parte", obrigatorias=["papel", "presenca"], opcionais=[], simetrica=False),
    "OCORRE_EM": dict(origem="Parte", destino="Lugar", obrigatorias=["ano_historia"], opcionais=[], simetrica=False),
    "SUCEDE": dict(origem="Parte", destino="Parte", obrigatorias=[], opcionais=[], simetrica=False),
    "PAI_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=["tipo_vinculo"], opcionais=[], simetrica=False),
    "MAE_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=[], opcionais=["tipo_vinculo"], simetrica=False),
    "CONJUGE_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=[], opcionais=[], simetrica=True),
    "ALIADO_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=["parte"], opcionais=[], simetrica=True),
    "INIMIGO_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=["parte"], opcionais=[], simetrica=True),
    "DERROTOU": dict(origem="Personagem", destino="Personagem", obrigatorias=["parte", "metodo"], opcionais=[], simetrica=False),
    "MENTOR_DE": dict(origem="Personagem", destino="Personagem", obrigatorias=["parte"], opcionais=[], simetrica=False),
    "USUARIO_DE": dict(origem="Personagem", destino="Stand", obrigatorias=["desde_parte"], opcionais=[], simetrica=False),
    "TEM_HABILIDADE": dict(origem="Stand", destino="Habilidade", obrigatorias=[], opcionais=[], simetrica=False),
}

ENUMS = {
    "papel": {"protagonista", "aliado", "vilao", "secundario"},
    "presenca": {"ativa", "flashback"},
    "tipo_vinculo": {"biologico", "corpo", "ilegitimo", "adotivo"},
    "tipo_inspiracao": {"tarô", "banda", "música", "álbum"},
}
CAMPOS_PARTE = {"numero", "parte_estreia", "parte", "desde_parte"}   # inteiros 1..6
CAMPOS_ANO = {"ano_publicacao", "ano_historia"}                      # inteiros

ID_REGEX = re.compile(r"^[a-z0-9_]+$")
RESERVADAS = {"tipo", "relacao"}

ROTULO_ANCESTRAL = {1: "pai/mãe", 2: "avô/avó", 3: "bisavô/bisavó", 4: "trisavô/trisavó", 5: "tetravô/tetravó"}
ROTULO_DESCENDENTE = {1: "filho(a)", 2: "neto(a)", 3: "bisneto(a)", 4: "trineto(a)", 5: "tetraneto(a)"}

CORES_NO = {"Parte": "#f4a261", "Personagem": "#4cc9f0", "Stand": "#c77dff",
            "Habilidade": "#80ed99", "Lugar": "#ffd166"}
FORMAS_NO = {"Parte": "box", "Personagem": "dot", "Stand": "diamond",
             "Habilidade": "triangle", "Lugar": "square"}
CORES_ARESTA = {"PAI_DE": "#ef476f", "MAE_DE": "#ef476f", "CONJUGE_DE": "#ff99c8",
                "ALIADO_DE": "#06d6a0", "INIMIGO_DE": "#e63946", "DERROTOU": "#ff6b35",
                "MENTOR_DE": "#ffd166", "USUARIO_DE": "#c77dff", "TEM_HABILIDADE": "#80ed99",
                "APARECE_EM": "#6c757d", "PROTAGONISTA_DE": "#f4a261",
                "OCORRE_EM": "#adb5bd", "SUCEDE": "#adb5bd"}


def _validar_propriedades(contexto: str, schema: dict, props: dict) -> None:
    """Valida obrigatórias, desconhecidas, enums e tipos básicos."""
    obrig, opc = schema["obrigatorias"], schema["opcionais"]
    usadas = {k for k in props if k in RESERVADAS}
    if usadas:
        raise ValidationError(f"{contexto}: propriedades reservadas {sorted(usadas)}.")
    faltando = [k for k in obrig if k not in props]
    if faltando:
        raise ValidationError(f"{contexto}: faltam propriedades obrigatórias {faltando}.")
    extras = [k for k in props if k not in obrig and k not in opc]
    if extras:
        raise ValidationError(f"{contexto}: propriedades não previstas no schema {extras}.")
    for k, v in props.items():
        if k in ENUMS and v not in ENUMS[k]:
            raise ValidationError(f"{contexto}: '{k}'={v!r} inválido (aceitos: {sorted(ENUMS[k])}).")
        if k in CAMPOS_PARTE:
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 6:
                raise ValidationError(f"{contexto}: '{k}' deve ser inteiro de 1 a 6 (recebido {v!r}).")
        if k in CAMPOS_ANO and (not isinstance(v, int) or isinstance(v, bool)):
            raise ValidationError(f"{contexto}: '{k}' deve ser inteiro (recebido {v!r}).")
        if k in ATRIBUTOS_STAND and v not in VALORES_ATRIBUTO:
            raise ValidationError(f"{contexto}: '{k}'={v!r} fora de {sorted(VALORES_ATRIBUTO)}.")
        if k == "nomes_alternativos" and not (isinstance(v, list) and all(isinstance(s, str) for s in v)):
            raise ValidationError(f"{contexto}: 'nomes_alternativos' deve ser lista de textos.")


def _normalizar(texto: str) -> str:
    """Minúsculas e sem acento (para busca por nome)."""
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).lower().strip()


# --------------------------------------------------------------------------
# Classe principal
# --------------------------------------------------------------------------
class KnowledgeGraph:
    def __init__(self) -> None:
        self.g = nx.MultiDiGraph()

    # ------------------------------ nós ---------------------------------
    def add_node(self, id: str, tipo: str, **props) -> None:
        if not ID_REGEX.match(id):
            raise ValidationError(f"ID inválido '{id}': use minúsculas, sem acento, com underscore.")
        if id in self.g:
            raise ValidationError(f"Já existe um nó com id '{id}'.")
        if tipo not in TIPOS_NO:
            raise ValidationError(f"Tipo de nó '{tipo}' não permitido (aceitos: {list(TIPOS_NO)}).")
        _validar_propriedades(f"Nó '{id}' ({tipo})", TIPOS_NO[tipo], props)
        self.g.add_node(id, tipo=tipo, **props)

    def update_node(self, id: str, **props) -> None:
        """Atualiza (ou acrescenta) propriedades; valida o resultado final."""
        no = self._no(id)
        novo = {k: v for k, v in no.items() if k != "tipo"}
        novo.update(props)
        _validar_propriedades(f"Nó '{id}' ({no['tipo']})", TIPOS_NO[no["tipo"]], novo)
        self.g.nodes[id].update(props)

    def remove_node(self, id: str) -> int:
        """Remove o nó e todas as relações incidentes. Retorna nº de relações removidas."""
        self._no(id)
        n = self.g.degree(id)
        self.g.remove_node(id)
        return n

    def get_node(self, id: str) -> dict:
        return {"id": id, **self._no(id)}

    def find_nodes(self, tipo: str | None = None, **filtros) -> list[dict]:
        """Busca por tipo e propriedades.
        Valor do filtro: igual ao atributo; lista/conjunto (qualquer um);
        função (predicado); se o atributo é lista, testa pertinência."""
        achados = []
        for id, d in self.g.nodes(data=True):
            if tipo and d["tipo"] != tipo:
                continue
            if all(self._casa(d.get(k), v) for k, v in filtros.items()):
                achados.append({"id": id, **d})
        return achados

    @staticmethod
    def _casa(attr, filtro) -> bool:
        if callable(filtro):
            return attr is not None and bool(filtro(attr))
        if isinstance(filtro, (list, set, tuple)):
            return attr in filtro
        if isinstance(attr, list):
            return filtro in attr
        return attr == filtro

    def buscar_por_nome(self, texto: str, tipo: str | None = None) -> list[dict]:
        """Busca sem acento/caixa em 'nome' e 'nomes_alternativos' (desambiguação)."""
        alvo = _normalizar(texto)
        res = []
        for id, d in self.g.nodes(data=True):
            if tipo and d["tipo"] != tipo:
                continue
            nomes = [d.get("nome", "")] + list(d.get("nomes_alternativos", []))
            if any(alvo in _normalizar(n) for n in nomes):
                res.append({"id": id, **d})
        return res

    def nome(self, id: str) -> str:
        return self._no(id).get("nome", id)

    def _no(self, id: str) -> dict:
        if id not in self.g:
            raise KGError(f"Nó '{id}' não encontrado.")
        return self.g.nodes[id]

    # ---------------------------- relações ------------------------------
    def add_relation(self, origem: str, relacao: str, destino: str, **props):
        if relacao not in RELACOES:
            raise ValidationError(f"Relação '{relacao}' desconhecida (aceitas: {list(RELACOES)}).")
        regra = RELACOES[relacao]
        t_o, t_d = self._no(origem)["tipo"], self._no(destino)["tipo"]
        if (t_o, t_d) != (regra["origem"], regra["destino"]):
            raise ValidationError(
                f"{relacao} exige {regra['origem']} -> {regra['destino']}, "
                f"mas recebeu {t_o} ({origem}) -> {t_d} ({destino}).")
        if origem == destino:
            raise ValidationError(f"{relacao}: auto-relação não permitida ({origem}).")
        _validar_propriedades(f"Relação {origem} -{relacao}-> {destino}", regra, props)
        if self._existe(origem, relacao, destino, props, regra["simetrica"]):
            raise ValidationError(f"Relação duplicada: {origem} -{relacao}-> {destino} {props}.")
        return self.g.add_edge(origem, destino, relacao=relacao, **props)

    def _existe(self, o, rel, d, props, simetrica) -> bool:
        pares = [(o, d)] + ([(d, o)] if simetrica else [])
        for a, b in pares:
            for _, dados in (self.g.get_edge_data(a, b) or {}).items():
                if dados["relacao"] == rel and {k: v for k, v in dados.items() if k != "relacao"} == props:
                    return True
        return False

    def remove_relation(self, origem: str, relacao: str, destino: str, **filtros) -> int:
        """Remove relações que casam com os filtros (em simétricas, nos dois sentidos)."""
        self._no(origem), self._no(destino)
        pares = [(origem, destino)]
        if RELACOES.get(relacao, {}).get("simetrica"):
            pares.append((destino, origem))
        removidas = 0
        for a, b in pares:
            for key, dados in list((self.g.get_edge_data(a, b) or {}).items()):
                if dados["relacao"] == relacao and all(dados.get(k) == v for k, v in filtros.items()):
                    self.g.remove_edge(a, b, key)
                    removidas += 1
        return removidas

    def get_relations(self, origem=None, relacao=None, destino=None, **filtros) -> list[dict]:
        res = []
        for u, v, d in self.g.edges(data=True):
            if origem and u != origem: continue
            if destino and v != destino: continue
            if relacao and d["relacao"] != relacao: continue
            if all(self._casa(d.get(k), val) for k, val in filtros.items()):
                res.append({"origem": u, "destino": v, **d})
        return res

    def neighbors(self, id: str, relacao: str | None = None, direcao: str = "ambas") -> list[dict]:
        """Vizinhos imediatos. direcao: 'saida', 'entrada' ou 'ambas'."""
        self._no(id)
        viz = []
        if direcao in ("saida", "ambas"):
            for _, v, d in self.g.out_edges(id, data=True):
                if not relacao or d["relacao"] == relacao:
                    viz.append({"id": v, "direcao": "saida", **d})
        if direcao in ("entrada", "ambas"):
            for u, _, d in self.g.in_edges(id, data=True):
                if not relacao or d["relacao"] == relacao:
                    viz.append({"id": u, "direcao": "entrada", **d})
        return viz

    # ------------------------- caminhos e redes -------------------------
    def _grafo_simples(self, relacoes=None, ignorar_tipos=(), ignorar_relacoes=()) -> nx.Graph:
        G = nx.Graph()
        G.add_nodes_from(n for n, d in self.g.nodes(data=True) if d["tipo"] not in ignorar_tipos)
        for u, v, d in self.g.edges(data=True):
            if relacoes and d["relacao"] not in relacoes: continue
            if d["relacao"] in ignorar_relacoes: continue
            if u in G and v in G:
                G.add_edge(u, v)
        return G

    def caminho(self, origem: str, destino: str, relacoes=None, ignorar_tipos=()) -> list[str] | None:
        """Menor caminho no grafo NÃO direcionado. `ignorar_tipos` (ex.: ('Parte','Lugar'))
        evita atalhos estruturais sem significado narrativo."""
        self._no(origem), self._no(destino)
        G = self._grafo_simples(relacoes=relacoes, ignorar_tipos=ignorar_tipos)
        if origem not in G or destino not in G:
            return None
        try:
            return nx.shortest_path(G, origem, destino)
        except nx.NetworkXNoPath:
            return None

    def descrever_caminho(self, caminho: list[str]) -> str:
        """Texto 'A -[REL]-> B <-[REL]- C' escolhendo uma aresta por par."""
        if not caminho:
            return "(sem caminho)"
        partes = [self.nome(caminho[0])]
        for a, b in zip(caminho, caminho[1:]):
            if self.g.has_edge(a, b):
                rel = next(iter(self.g[a][b].values()))["relacao"]
                seta = f" -[{rel}]-> "
            else:
                rel = next(iter(self.g[b][a].values()))["relacao"]
                seta = f" <-[{rel}]- "
            partes.append(seta + self.nome(b))
        return "".join(partes)

    def mais_conectados(self, n: int = 10, tipo: str | None = "Personagem",
                        excluir_relacoes=(), metrica: str = "grau") -> list[tuple]:
        """Ranking de centralidade. metrica: 'grau' ou 'intermediacao' (betweenness)."""
        if metrica == "grau":
            valores = defaultdict(int)
            for u, v, d in self.g.edges(data=True):
                if d["relacao"] in excluir_relacoes: continue
                valores[u] += 1
                valores[v] += 1
        elif metrica == "intermediacao":
            valores = nx.betweenness_centrality(self._grafo_simples(ignorar_relacoes=excluir_relacoes))
        else:
            raise KGError("metrica deve ser 'grau' ou 'intermediacao'.")
        ids = [i for i, d in self.g.nodes(data=True) if tipo is None or d["tipo"] == tipo]
        rank = sorted(((i, self.nome(i), valores.get(i, 0)) for i in ids),
                      key=lambda t: (-t[2], t[1]))
        return rank[:n]

    # ------------------- genealogia (parentescos derivados) --------------
    def pais(self, id: str, vinculos=None) -> list[str]:
        self._no(id)
        return [u for u, _, d in self.g.in_edges(id, data=True)
                if d["relacao"] in ("PAI_DE", "MAE_DE")
                and (vinculos is None or d.get("tipo_vinculo", "biologico") in vinculos)]

    def filhos(self, id: str, vinculos=None) -> list[str]:
        self._no(id)
        return [v for _, v, d in self.g.out_edges(id, data=True)
                if d["relacao"] in ("PAI_DE", "MAE_DE")
                and (vinculos is None or d.get("tipo_vinculo", "biologico") in vinculos)]

    def _fecho(self, id: str, passo) -> dict[str, int]:
        visto, fila = {}, deque([(id, 0)])
        while fila:
            atual, ger = fila.popleft()
            for prox in passo(atual):
                if prox not in visto and prox != id:
                    visto[prox] = ger + 1
                    fila.append((prox, ger + 1))
        return visto

    def ancestrais(self, id: str, vinculos=None) -> dict[str, int]:
        """Fecho transitivo de PAI_DE/MAE_DE para cima. {ancestral: geração}."""
        return self._fecho(id, lambda x: self.pais(x, vinculos))

    def descendentes(self, id: str, vinculos=None) -> dict[str, int]:
        """Fecho transitivo de PAI_DE/MAE_DE para baixo. {descendente: geração}."""
        return self._fecho(id, lambda x: self.filhos(x, vinculos))

    def irmaos(self, id: str) -> dict[str, str]:
        """Irmãos derivados de pais em comum. 'meio-irmão' se o conjunto de pais difere.
        Limite: pais fora do grafo não são conhecidos."""
        meus = set(self.pais(id))
        res = {}
        for p in meus:
            for f in self.filhos(p):
                if f == id: continue
                dele = set(self.pais(f))
                res[f] = "irmão" if dele == meus else "meio-irmão"
        return res

    def tios(self, id: str) -> dict[str, str]:
        """Irmãos (ou meio-irmãos) dos pais: 'tio' ou 'meio-tio'."""
        res = {}
        for p in self.pais(id):
            for irm, rot in self.irmaos(p).items():
                novo = "tio" if rot == "irmão" else "meio-tio"
                if res.get(irm) != "tio":
                    res[irm] = novo
        return res

    # --------------------------- qualidade -------------------------------
    def estatisticas(self) -> dict:
        nos, rels = defaultdict(int), defaultdict(int)
        for _, d in self.g.nodes(data=True): nos[d["tipo"]] += 1
        for _, _, d in self.g.edges(data=True): rels[d["relacao"]] += 1
        simples = self._grafo_simples()
        return {
            "total_nos": self.g.number_of_nodes(),
            "total_arestas": self.g.number_of_edges(),
            "nos_por_tipo": dict(nos),
            "arestas_por_relacao": dict(rels),
            "componentes_conexos": nx.number_connected_components(simples),
            "densidade": round(nx.density(simples), 4),
        }

    def validar(self) -> tuple[list[str], list[str]]:
        """Revalida o grafo inteiro. Retorna (erros, avisos)."""
        erros, avisos = [], []
        for id, d in self.g.nodes(data=True):
            t = d.get("tipo")
            if t not in TIPOS_NO:
                erros.append(f"{id}: tipo inválido {t!r}"); continue
            try:
                _validar_propriedades(f"Nó '{id}'", TIPOS_NO[t], {k: v for k, v in d.items() if k != "tipo"})
            except ValidationError as e:
                erros.append(str(e))
        for u, v, d in self.g.edges(data=True):
            regra = RELACOES.get(d.get("relacao"))
            if not regra:
                erros.append(f"{u}->{v}: relação inválida {d.get('relacao')!r}"); continue
            if (self.g.nodes[u]["tipo"], self.g.nodes[v]["tipo"]) != (regra["origem"], regra["destino"]):
                erros.append(f"{u} -{d['relacao']}-> {v}: tipos de origem/destino incorretos")
            try:
                _validar_propriedades(f"{u} -{d['relacao']}-> {v}", regra, {k: x for k, x in d.items() if k != "relacao"})
            except ValidationError as e:
                erros.append(str(e))
            if regra["simetrica"] and self.g.has_edge(v, u) and any(
                    x["relacao"] == d["relacao"] and {k: y for k, y in x.items()} == dict(d)
                    for x in self.g[v][u].values()):
                erros.append(f"Relação simétrica armazenada duas vezes: {u} <-> {v} ({d['relacao']})")
        for id, d in self.g.nodes(data=True):
            if self.g.degree(id) == 0:
                avisos.append(f"Nó isolado: {id}")
            if d["tipo"] == "Stand":
                if not self.get_relations(destino=id, relacao="USUARIO_DE"):
                    avisos.append(f"Stand sem usuário: {id}")
                if not self.get_relations(origem=id, relacao="TEM_HABILIDADE"):
                    avisos.append(f"Stand sem habilidade: {id}")
            if d["tipo"] == "Personagem" and not self.get_relations(origem=id, relacao="APARECE_EM"):
                avisos.append(f"Personagem sem APARECE_EM: {id}")
        return erros, avisos

    def copiar(self) -> "KnowledgeGraph":
        novo = KnowledgeGraph()
        novo.g = self.g.copy()
        return novo

    # ----------------------------- JSON ---------------------------------
    def exportar_json(self, caminho: str | Path, metadados: dict | None = None) -> None:
        dados = {
            "metadados": metadados or {},
            "nos": [{"id": i, "tipo": d["tipo"],
                     "propriedades": {k: v for k, v in d.items() if k != "tipo"}}
                    for i, d in self.g.nodes(data=True)],
            "arestas": [{"origem": u, "relacao": d["relacao"], "destino": v,
                         "propriedades": {k: x for k, x in d.items() if k != "relacao"}}
                        for u, v, d in self.g.edges(data=True)],
        }
        Path(caminho).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def importar_json(cls, caminho: str | Path) -> "KnowledgeGraph":
        """Carrega o JSON validando cada nó e aresta (falha com mensagem clara)."""
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        kg = cls()
        for i, n in enumerate(dados["nos"]):
            try:
                kg.add_node(n["id"], n["tipo"], **n.get("propriedades", {}))
            except (KeyError, KGError) as e:
                raise ValidationError(f"nós[{i}]: {e}") from e
        for i, a in enumerate(dados["arestas"]):
            try:
                kg.add_relation(a["origem"], a["relacao"], a["destino"], **a.get("propriedades", {}))
            except (KeyError, KGError) as e:
                raise ValidationError(f"arestas[{i}]: {e}") from e
        return kg

    # --------------------------- visualização ---------------------------
    def visualizar_html(self, caminho: str | Path = "grafo_jojo.html", tipos=None,
                        relacoes=None, altura: str = "900px", rotulos_arestas: bool = False) -> Path:
        """Gera HTML interativo (PyVis). `tipos`/`relacoes` filtram o que é desenhado."""
        from pyvis.network import Network

        net = Network(height=altura, width="100%", directed=False, bgcolor="#111827",
                      font_color="#f3f4f6", cdn_resources="remote")
        incluidos = {i for i, d in self.g.nodes(data=True) if not tipos or d["tipo"] in tipos}
        grau = defaultdict(int)
        arestas = [(u, v, d) for u, v, d in self.g.edges(data=True)
                   if u in incluidos and v in incluidos and (not relacoes or d["relacao"] in relacoes)]
        for u, v, _ in arestas:
            grau[u] += 1; grau[v] += 1

        for i in incluidos:
            d = self.g.nodes[i]
            detalhes = "\n".join(f"{k}: {', '.join(x) if isinstance(x, list) else x}"
                                 for k, x in d.items() if k != "tipo")
            net.add_node(i, label=d["nome"], title=f"[{d['tipo']}]\n{detalhes}",
                         color=CORES_NO[d["tipo"]], shape=FORMAS_NO[d["tipo"]],
                         size=10 + 3 * math.sqrt(grau[i]))
        for u, v, d in arestas:
            extra = {k: x for k, x in d.items() if k != "relacao"}
            titulo = d["relacao"] + (f"\n{extra}" if extra else "")
            opcoes = dict(title=titulo, color=CORES_ARESTA.get(d["relacao"], "#999"),
                          arrows="" if RELACOES[d["relacao"]]["simetrica"] else "to")
            if rotulos_arestas:
                opcoes["label"] = d["relacao"]
            net.add_edge(u, v, **opcoes)
        net.barnes_hut(gravity=-9000, central_gravity=0.25, spring_length=140, spring_strength=0.03)

        html = net.generate_html(notebook=False)
        legenda = ("<div style='position:fixed;top:10px;left:10px;z-index:10;background:#1f2937;"
                   "color:#f3f4f6;padding:8px 12px;border-radius:8px;font:13px sans-serif'>"
                   + "".join(f"<div><span style='color:{c}'>&#9679;</span> {t}</div>"
                             for t, c in CORES_NO.items()) + "</div>")
        html = html.replace("<body>", "<body>" + legenda, 1)
        destino = Path(caminho)
        destino.write_text(html, encoding="utf-8")
        return destino
