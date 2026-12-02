"""
consultas.py
============
Demonstração: carga do JSON, estatísticas, CRUD, as 8 consultas do trabalho
e geração das visualizações HTML.

Uso:
    python consultas.py                 # tudo, incluindo os HTML
    python consultas.py --sem-html      # só o console
"""
import sys
from collections import defaultdict
from pathlib import Path

from knowledge_graph import KGError, KnowledgeGraph, ROTULO_ANCESTRAL, ROTULO_DESCENDENTE

ARQUIVO = Path(__file__).with_name("jojo_kg.json")
kg = KnowledgeGraph.importar_json(ARQUIVO)


def titulo(texto: str) -> None:
    print(f"\n{'=' * 70}\n{texto}\n{'=' * 70}")


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------
def q1_stands_com_poder(kg, nivel="A"):
    """Stands com poder (destrutivo) igual a `nivel`, com o usuário."""
    res = []
    for s in kg.find_nodes("Stand", poder=nivel):
        usuarios = [kg.nome(r["origem"]) for r in kg.get_relations(
            destino=s["id"], relacao="USUARIO_DE")]
        res.append((s["nome"], s["parte_estreia"], ", ".join(usuarios)))
    return sorted(res, key=lambda t: (t[1], t[0]))


def q2_genealogia(kg, id):
    """Ancestrais e descendentes (fecho transitivo de PAI_DE e MAE_DE)."""
    anc = kg.ancestrais(id)
    desc = kg.descendentes(id)
    return (sorted(((g, kg.nome(i)) for i, g in anc.items())),
            sorted(((g, kg.nome(i)) for i, g in desc.items())))


def q3_tios(kg, id):
    """Tios e meio-tios, derivados de PAI_DE/MAE_DE."""
    return {kg.nome(i): rot for i, rot in kg.tios(id).items()}


def q4_caminho(kg, a, b):
    """Menor caminho no grafo não direcionado, com e sem atalhos estruturais."""
    completo = kg.caminho(a, b)
    narrativo = kg.caminho(a, b, ignorar_tipos=(
        "Parte", "Lugar", "Habilidade"))
    return completo, narrativo


def q5_centralidade(kg, n=10):
    por_grau = kg.mais_conectados(n, "Personagem")
    por_grau_narrativo = kg.mais_conectados(n, "Personagem",
                                            excluir_relacoes=("APARECE_EM", "PROTAGONISTA_DE"))
    por_inter = kg.mais_conectados(n, "Personagem", metrica="intermediacao")
    return por_grau, por_grau_narrativo, por_inter


def q6_varias_partes(kg):
    """Personagens com presença 'ativa' em mais de uma Parte."""
    partes = defaultdict(set)
    for r in kg.get_relations(relacao="APARECE_EM", presenca="ativa"):
        partes[r["origem"]].add(int(r["destino"].split("_")[1]))
    return sorted(((kg.nome(i), sorted(p)) for i, p in partes.items() if len(p) > 1),
                  key=lambda t: (-len(t[1]), t[0]))


def q7_habilidades_compartilhadas(kg):
    """Habilidades que mais de um Stand possui."""
    por_hab = defaultdict(list)
    for r in kg.get_relations(relacao="TEM_HABILIDADE"):
        por_hab[r["destino"]].append(kg.nome(r["origem"]))
    return sorted(((kg.nome(h), sorted(s)) for h, s in por_hab.items() if len(s) > 1),
                  key=lambda t: (-len(t[1]), t[0]))


def q8_derrotou_usuario_na_propria_parte(kg):
    """DERROTOU em que o derrotado usa um Stand que estreou na mesma parte do combate."""
    res = []
    for r in kg.get_relations(relacao="DERROTOU"):
        for u in kg.get_relations(origem=r["destino"], relacao="USUARIO_DE"):
            stand = kg.get_node(u["destino"])
            if stand["parte_estreia"] == r["parte"]:
                res.append((kg.nome(r["origem"]), kg.nome(r["destino"]), stand["nome"],
                            r["parte"], r["metodo"]))
    return sorted(res, key=lambda t: (t[3], t[0]))


# ---------------------------------------------------------------------------
# Demonstração
# ---------------------------------------------------------------------------
def demo_crud(kg):
    titulo("OPERAÇÕES DE MANIPULAÇÃO (em uma cópia do grafo)")
    c = kg.copiar()
    c.add_node("tomoko_higashikata", "Personagem",
               nome="Tomoko Higashikata", especie="humano")
    c.add_relation("tomoko_higashikata", "MAE_DE", "josuke_higashikata")
    c.add_relation("tomoko_higashikata", "APARECE_EM",
                   "parte_4", papel="secundario", presenca="ativa")
    print("add_node + add_relation  ->", c.get_node("tomoko_higashikata")["nome"],
          "| pais de Josuke:", [c.nome(p) for p in c.pais("josuke_higashikata")])
    c.update_node("tomoko_higashikata", nomes_alternativos=["Tomoko"])
    print("update_node              ->", c.get_node("tomoko_higashikata"))
    print("find_nodes('Stand', parte_estreia=6) ->",
          [s["nome"] for s in c.find_nodes("Stand", parte_estreia=6)])
    print("buscar_por_nome('doppio') ->",
          [n["nome"] for n in c.buscar_por_nome("doppio")])
    print("neighbors(Jotaro, USUARIO_DE) ->",
          [(c.nome(v["id"]), v["desde_parte"]) for v in c.neighbors("jotaro_kujo", "USUARIO_DE", "saida")])
    n = c.remove_relation("tomoko_higashikata", "MAE_DE", "josuke_higashikata")
    print(f"remove_relation          -> {n} relação removida")
    n = c.remove_node("tomoko_higashikata")
    print(f"remove_node              -> nó removido junto com {n} relações")
    for descricao, fn in [
        ("Relação com tipos errados", lambda: c.add_relation(
            "star_platinum", "PAI_DE", "jotaro_kujo", tipo_vinculo="biologico")),
        ("Propriedade obrigatória ausente", lambda: c.add_relation(
            "jotaro_kujo", "DERROTOU", "dio_brando", parte=3)),
        ("Valor fora do enum", lambda: c.add_relation("jotaro_kujo",
         "APARECE_EM", "parte_3", papel="heroi", presenca="ativa")),
        ("Tipo de nó inexistente", lambda: c.add_node(
            "x", "Organizacao", nome="Passione")),
    ]:
        try:
            fn()
        except KGError as e:
            print(f"Validação ({descricao}) -> {e}")


def _bloco_manual(linhas_codigo: list[str], saida: str) -> None:
    """Imprime o código manual comentado com '//' seguido do retorno da operação."""
    for linha in linhas_codigo:
        print(f"//{linha}")
    print()
    print(saida)
    print("-" * 70)


def demo_apresentacao(kg):
    """Demonstração em cópia exibindo o código manual comentado acima de cada retorno."""
    titulo("DEMO DE OPERAÇÕES E CONSULTAS (EM CÓPIA DO GRAFO)")
    c = kg.copiar()

    # 1. Adicionar um nó (e relação)
    novo_id = "tomoko_higashikata"
    c.add_node(novo_id, "Personagem",
               nome="Tomoko Higashikata", especie="humano")
    c.add_relation(novo_id, "MAE_DE", "josuke_higashikata")
    _bloco_manual(
        [
            'c = kg.copiar()',
            'c.add_node("tomoko_higashikata", "Personagem", nome="Tomoko Higashikata", especie="humano")',
            'c.add_relation("tomoko_higashikata", "MAE_DE", "josuke_higashikata")',
            'c.get_node("tomoko_higashikata")',
        ],
        f"Adicionado -> {c.get_node(novo_id)} | Total de nós: {c.estatisticas()['total_nos']}",
    )

    # 2. Remover uma relação entre nós existentes
    origem_rel, relacao_alvo, destino_rel = "jotaro_kujo", "INIMIGO_DE", "hol_horse"
    removidas = c.remove_relation(origem_rel, relacao_alvo, destino_rel)
    _bloco_manual(
        [
            'c.remove_relation("jotaro_kujo", "INIMIGO_DE", "hol_horse")',
            'c.get_relations(origem="jotaro_kujo", relacao="INIMIGO_DE", destino="hol_horse")',
        ],
        f"Relações removidas: {removidas} | Restantes: {len(c.get_relations(origem=origem_rel, relacao=relacao_alvo, destino=destino_rel))}",
    )

    # 3. Exibir o grau do nó de Jotaro Kujo
    jotaro_id = "jotaro_kujo"
    grau_total = c.grau(jotaro_id)
    grau_saida = c.grau(jotaro_id, direcao="saida")
    grau_entrada = c.grau(jotaro_id, direcao="entrada")
    _bloco_manual(
        [
            'jotaro_id = "jotaro_kujo"',
            'grau_total = c.grau(jotaro_id)',
            'grau_total',
        ],
        f"Grau total de {c.nome(jotaro_id)}: {grau_total} (saídas: {grau_saida}, entradas: {grau_entrada})",
    )

    # 4. Menor distância entre 2 nós existentes
    no_a, no_b = "jotaro_kujo", "giorno_giovanna"
    caminho_completo = c.caminho(no_a, no_b)
    distancia_completa = len(caminho_completo) - \
        1 if caminho_completo else None
    caminho_narrativo = c.caminho(
        no_a, no_b, ignorar_tipos=("Parte", "Lugar", "Habilidade"))
    distancia_narrativa = len(caminho_narrativo) - \
        1 if caminho_narrativo else None
    _bloco_manual(
        [
            'caminho = c.caminho("jotaro_kujo", "giorno_giovanna", ignorar_tipos=("Parte", "Lugar", "Habilidade"))',
            'len(caminho) - 1',
            'c.descrever_caminho(caminho)',
        ],
        (
            f"Menor distância (completo): {distancia_completa} aresta(s) | {c.descrever_caminho(caminho_completo)}\n"
            f"Menor distância (sem estruturais): {distancia_narrativa} aresta(s) | {c.descrever_caminho(caminho_narrativo)}"
        ),
    )


def main(
    gerar_html: bool = True,
    apenas_demo: bool = False,
    apenas_estatisticas: bool = False,
):
    kg = KnowledgeGraph.importar_json(ARQUIVO)

    # Caso seja a flag da apresentação (--demo), roda apenas a demonstração guiada
    if apenas_demo:
        demo_apresentacao(kg)
        return

    # Bloco padrão: executa todas as saídas originais do script
    titulo("ESTATÍSTICAS DA BASE")
    est = kg.estatisticas()
    print(
        f"Nós: {est['total_nos']} | Arestas: {est['total_arestas']} | "
        f"Componentes conexos: {est['componentes_conexos']} | Densidade: {est['densidade']}"
    )
    print("Nós por tipo: ", est["nos_por_tipo"])
    print("Arestas por relação:", est["arestas_por_relacao"])
    erros, avisos = kg.validar()
    print(f"Validação: {len(erros)} erros, {len(avisos)} avisos")

    # Demonstração de CRUD interna
    demo_crud(kg)

    # Exibição das 8 consultas originais
    titulo("1. Stands com poder A")
    for nome, parte, usr in q1_stands_com_poder(kg):
        print(f" Parte {parte} | {nome:<24} usuário: {usr}")

    titulo("2. Ancestrais e descendentes (fecho transitivo de PAI_DE/MAE_DE)")
    for alvo in ["jonathan_joestar", "jolyne_cujoh"]:
        anc, desc = q2_genealogia(kg, alvo)
        print(f" {kg.nome(alvo)}")
        print(
            " Ancestrais: ",
            [f"{n} ({ROTULO_ANCESTRAL.get(g, g)})" for g, n in anc]
            or "nenhum no grafo",
        )
        print(
            " Descendentes:",
            [f"{n} ({ROTULO_DESCENDENTE.get(g, g)})" for g, n in desc]
            or "nenhum",
        )

    titulo("3. Tio / meio-tio (derivado de pais em comum)")
    for alvo in ["jotaro_kujo", "josuke_higashikata"]:
        print(f" Tios de {kg.nome(alvo)}:", q3_tios(kg, alvo) or "nenhum")
        print(
            " Irmãos de Holly Kujo:",
            {kg.nome(i): r for i, r in kg.irmaos("holly_kujo").items()},
        )

    titulo("4. Caminho mais curto")
    for a, b in [
        ("dio_brando", "giorno_giovanna"),
        ("dio_brando", "jolyne_cujoh"),
    ]:
        completo, narrativo = q4_caminho(kg, a, b)
        print(f" {kg.nome(a)} -> {kg.nome(b)}")
        print(
            f" Completo ({len(completo) - 1} arestas): {kg.descrever_caminho(completo)}"
        )
        print(
            f" Narrativo ({len(narrativo) - 1} arestas): {kg.descrever_caminho(narrativo)}"
        )

    titulo("5. Personagens mais conectados")
    g, gn, bt = q5_centralidade(kg, 8)
    print(" Grau total: ", [f"{n} ({v})" for _, n, v in g])
    print(
        " Grau (sem APARECE_EM/PROT.):", [f"{n} ({v})" for _, n, v in gn]
    )
    print(" Intermediação (betweenness):", [
          f"{n} ({v:.3f})" for _, n, v in bt])

    titulo("6. Personagens com presença ativa em mais de uma Parte")
    for nome, partes in q6_varias_partes(kg):
        print(f" {nome:<26} Partes {partes}")

    titulo("7. Stands que compartilham a mesma habilidade")
    for hab, stands in q7_habilidades_compartilhadas(kg):
        print(f" {hab:<22} {', '.join(stands)}")

    titulo("8. Quem derrotou um usuário de Stand na própria parte")
    for (
        vencedor,
        derrotado,
        stand,
        parte,
        metodo,
    ) in q8_derrotou_usuario_na_propria_parte(kg):
        print(
            f" Parte {parte}: {vencedor} derrotou {derrotado} ({stand}) - {metodo}"
        )

    # Geração dos arquivos HTML
    if gerar_html:
        titulo("VISUALIZAÇÃO")
        pasta = ARQUIVO.parent
        p1 = kg.visualizar_html(pasta / "grafo_completo.html")
        p2 = kg.visualizar_html(
            pasta / "grafo_personagens.html",
            tipos={"Personagem"},
            relacoes={
                "PAI_DE",
                "MAE_DE",
                "CONJUGE_DE",
                "ALIADO_DE",
                "INIMIGO_DE",
                "DERROTOU",
                "MENTOR_DE",
            },
        )


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    args = set(sys.argv[1:])

    # Permite rodar apenas a demonstração, ou rodar o conteúdo completo
    main(
        gerar_html="--sem-html" not in args,
        apenas_demo="--demo" in args,
        apenas_estatisticas="--estatisticas" in args,
    )


