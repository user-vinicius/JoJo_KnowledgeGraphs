"""
CLI do Knowledge Graph de JoJo: shell interativo, demo e geração de HTML.

    python cli.py                      # shell interativo
    python cli.py --demo               # consultas de exemplo
    python cli.py --html grafo.html    # visualização PyVis
    python cli.py --familia arv.html   # árvore genealógica
"""
import argparse
import json
import os
import shlex

from jojo_kg import GrafoError, KnowledgeGraph


# ----------------------------------------------------------------------------
# SHELL INTERATIVO (consultas ao vivo na apresentação)
# ----------------------------------------------------------------------------
AJUDA = """
Comandos (ids como jotaro_kujo, star_platinum, hamon):
  resumo                         contagem de nós e arestas
  usuarios <poder|stand>         lista usuários (ex.: usuarios hamon)
  contar <poder|stand>           quantos usuários
  stand <personagem>             Stands e poderes de um personagem
  evolucoes <stand>              formas evoluídas
  parte <n> [papel]              personagens de uma parte (papel: Protagonista, Aliado, ...)
  parentesco <a> <b>             o que A é de B (calculado)
  pais|filhos|avos|netos|irmaos|tios|sobrinhos <id>
  ancestrais|descendentes <id>
  caminho <a> <b> [REL,REL]      menor caminho (opcional: relações a ignorar)
  top [n] [Tipo]                 nós mais conectados (Tipo: Personagem, Stand, ...)
  buscar <texto>                 busca por nome
  especie <especie>              personagens de uma espécie
  no <id>                        mostra o nó      vizinhos <id> [REL]
  grau <id>                      nº de ligações do nó (entrada + saída)
  add_no <id> <Tipo> chave=valor ...      (ex.: add_no x Personagem "nome=Fulano" especie=humano)
                                          Tipo com espaço: Outros_Poderes
  add_rel <origem> <REL> <destino> chave=valor ...
  rem_no <id>    rem_rel <origem> <REL> <destino>    rem_tipo <Tipo>
  salvar [arquivo]   html [arquivo]   familia [arquivo]   ajuda   sair
"""


def _nome(kg, id_):
    return f"{kg.g.nodes[id_]['nome']} ({id_})" if id_ in kg.g else id_


def _lista(kg, ids):
    return "\n".join(f"  - {_nome(kg, i)}" for i in ids) or "  (nenhum)"


def _parse_kv(tokens):
    out = {}
    for t in tokens:
        if "=" not in t:
            raise GrafoError(f"argumento inválido '{t}' (use chave=valor)")
        k, v = t.split("=", 1)
        out[k] = int(v) if v.isdigit() else v
        if k == "especie":
            out[k] = [x.strip() for x in str(v).split(",")]
    return out


def executar(kg, linha, arquivo_json):
    p = shlex.split(linha)
    if not p:
        return True
    cmd, a = p[0].lower(), p[1:]
    if cmd in ("sair", "exit", "quit"):
        return False
    if cmd == "ajuda":
        print(AJUDA)
    elif cmd == "resumo":
        r = kg.resumo()
        print(f"nós: {r['nos']} | arestas: {r['arestas']}")
        print("  por tipo:    ", r["nos_por_tipo"])
        print("  por relação: ", r["arestas_por_relacao"])
    elif cmd == "usuarios":
        ids = kg.usuarios_de(a[0], incluir_evolucoes=True)
        print(f"{len(ids)} usuário(s) de {a[0]}:\n{_lista(kg, ids)}")
    elif cmd == "contar":
        print(kg.contar_usuarios(a[0], incluir_evolucoes=True))
    elif cmd == "stand":
        print("Stands :", [_nome(kg, s) for s in kg.stands_de(a[0])])
        print("Poderes:", [_nome(kg, s) for s in kg.poderes_de(a[0])])
    elif cmd == "evolucoes":
        print(_lista(kg, kg.evolucoes(a[0])))
    elif cmd == "parte":
        print(_lista(kg, kg.personagens_da_parte(int(a[0]), papel=a[1] if len(a) > 1 else None)))
    elif cmd == "parentesco":
        print(f"{_nome(kg, a[0])} é: {kg.parentesco(a[0], a[1]) or 'sem parentesco derivado'} de {_nome(kg, a[1])}")
    elif cmd in ("pais", "filhos", "avos", "netos"):
        print(_lista(kg, getattr(kg, cmd)(a[0])))
    elif cmd in ("irmaos", "tios", "sobrinhos"):
        for r in getattr(kg, cmd)(a[0]):
            print(f"  - {_nome(kg, r['id'])}: {r['tipo']}")
    elif cmd in ("ancestrais", "descendentes"):
        for i, g in getattr(kg, cmd)(a[0]):
            print(f"  - {_nome(kg, i)}  [{g} geração(ões)]")
    elif cmd == "caminho":
        excl = tuple(a[2].upper().split(",")) if len(a) > 2 else ()
        passos = kg.caminho(a[0], a[1], excluir_relacoes=excl, detalhar=True)
        print("\n".join(passos) if passos else "sem caminho")
    elif cmd == "top":
        n = int(a[0]) if a and a[0].isdigit() else 10
        tipo = a[-1].replace("_", " ") if a and not a[-1].isdigit() else None
        for i, nome, g in kg.mais_conectados(n, tipo):
            print(f"  {g:3d}  {nome} ({i})")
    elif cmd == "buscar":
        print(_lista(kg, [r["id"] for r in kg.find_nodes(nome_contem=" ".join(a))]))
    elif cmd == "especie":
        print(_lista(kg, [r["id"] for r in kg.find_nodes("Personagem", especie=" ".join(a))]))
    elif cmd == "grau":
        if a[0] not in kg.g:
            raise GrafoError(f"nó '{a[0]}' não existe")
        ent, sai = kg.g.in_degree(a[0]), kg.g.out_degree(a[0])
        print(f"{_nome(kg, a[0])}: grau {kg.g.degree(a[0])} (entrada: {ent}, saída: {sai})")
    elif cmd == "no":
        print(json.dumps(kg.get_node(a[0]), ensure_ascii=False, indent=2))
    elif cmd == "vizinhos":
        for r in kg.neighbors(a[0], a[1].upper() if len(a) > 1 else None):
            seta = "->" if r["direcao"] == "saida" else "<-"
            print(f"  {seta} [{r['relacao']}] {_nome(kg, r['id'])} {r['propriedades'] or ''}")
    elif cmd == "add_no":
        kg.add_node(a[0], a[1].replace("_", " "), **_parse_kv(a[2:]))
        print("ok")
    elif cmd == "add_rel":
        kg.add_relation(a[0], a[1].upper(), a[2], **_parse_kv(a[3:]))
        print("ok")
    elif cmd == "rem_no":
        print(kg.remove_node(a[0], remover_stands_orfaos=True))
    elif cmd == "rem_rel":
        kg.remove_relation(a[0], a[1].upper(), a[2])
        print("ok")
    elif cmd == "rem_tipo":
        print(kg.remove_tipo(a[0].replace("_", " ")))
    elif cmd == "salvar":
        kg.exportar_json(a[0] if a else arquivo_json)
        print("salvo")
    elif cmd == "familia":
        print("gerado:", kg.visualizar(a[0] if a else "arvore_familia.html", layout="familia"))
    elif cmd == "html":
        print("gerado:", kg.visualizar(a[0] if a else "grafo_jojo.html"))
    else:
        print("comando desconhecido; digite 'ajuda'")
    return True


def demo(kg):
    print("== Resumo =="); executar(kg, "resumo", "")
    print("\n== Quantos usuários de Hamon? =="); executar(kg, "usuarios hamon", "")
    print("\n== Usuários de Vampirismo =="); executar(kg, "usuarios vampirismo", "")
    print("\n== Stand do Giorno + evoluções =="); executar(kg, "stand giorno_giovanna", ""); executar(kg, "evolucoes whitesnake", "")
    print("\n== Josuke é o quê do Jotaro? =="); executar(kg, "parentesco josuke_higashikata jotaro_kujo", "")
    print("\n== Descendentes de Jonathan =="); executar(kg, "descendentes jonathan_joestar", "")
    print("\n== Tios do Jotaro =="); executar(kg, "tios jotaro_kujo", "")
    print("\n== Caminho Dio -> Jolyne (sem passar por Partes) =="); executar(kg, "caminho dio_brando jolyne_cujoh APARECE_EM,PROTAGONISTA_DE,SUCEDE", "")
    print("\n== Mais conectados =="); executar(kg, "top 8", "")
    print("\n== Grau do Jotaro =="); executar(kg, "grau jotaro_kujo", "")
    print("\n== Aliados da Parte 5 =="); executar(kg, "parte 5 Aliado", "")


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Knowledge Graph de JoJo (Partes 1-6)")
    ap.add_argument("json", nargs="?", default=os.path.join(base, "dados_jojo.json"))
    ap.add_argument("--demo", action="store_true", help="executa consultas de exemplo")
    ap.add_argument("--html", metavar="ARQ", help="gera visualização PyVis e sai")
    ap.add_argument("--familia", metavar="ARQ", help="gera a árvore genealógica (PAI_DE/MAE_DE/CONJUGE_DE) e sai")
    args = ap.parse_args()

    kg = KnowledgeGraph.importar_json(args.json)
    r = kg.resumo()
    print(f"Grafo carregado: {r['nos']} nós, {r['arestas']} arestas.")
    for av in kg.avisos:
        print("  aviso:", av)
    if args.familia:
        print("Árvore gerada em", kg.visualizar(args.familia, layout="familia"))
    elif args.html:
        print("HTML gerado em", kg.visualizar(args.html))
    elif args.demo:
        demo(kg)
    else:
        print("Digite 'ajuda' para ver os comandos.")
        while True:
            try:
                linha = input("jojo> ")
                if not executar(kg, linha, args.json):
                    break
            except (GrafoError, IndexError, ValueError, KeyError) as e:
                print("erro:", e)
            except (EOFError, KeyboardInterrupt):
                break


if __name__ == "__main__":
    main()
