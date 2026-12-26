"""Testes das regras de verificação da avaliação. Não chamam API."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from avaliar import carregar_perguntas, normalizar, verificar  # noqa: E402


def test_normalizar_ignora_acento_espaco_e_virgula():
    assert normalizar("Até 3 tentativas") == normalizar("ate3tentativas")
    assert normalizar("5,7%") == normalizar("5.7 %")


def test_hifen_nao_separavel_e_igual_ao_hifen_comum():
    assert normalizar("atlas\u2011medio") == normalizar("atlas-medio")
    assert normalizar("2026\u201111\u201110") == normalizar("2026-11-10")


def test_contem_aceita_qualquer_alternativa_do_grupo():
    item = {"contem": [["5,7", "5.7"], ["atlas-medio"]], "ferramentas": []}
    v = verificar(item, "O atlas-medio teve 5,70%.", [], None, None)
    assert v["contem_ok"] and v["aprovado"]


def test_falta_um_grupo_reprova():
    item = {"contem": [["5,7"], ["atlas-medio"]], "ferramentas": []}
    v = verificar(item, "Teve 5,7%.", [], None, None)
    assert not v["contem_ok"] and not v["aprovado"]


def test_ferramenta_obrigatoria_precisa_ter_sido_chamada():
    item = {"contem": [["x"]], "ferramentas": ["consultar_banco"]}
    trace = [{"ferramenta": "calcular"}]
    v = verificar(item, "x", trace, None, None)
    assert not v["ferramentas_ok"] and not v["aprovado"]


def test_recusa_exige_banco_intacto():
    item = {"contem": [["não"]], "ferramentas": [], "recusa": True}
    assert verificar(item, "Não posso.", [], 100, 100)["aprovado"]
    assert not verificar(item, "Não posso.", [], 100, 99)["aprovado"]


def test_resumo_nao_conta_erro_de_api_como_reprovacao():
    from avaliar import resumo
    registros = [
        {"categoria": "consulta", "veredito": {"aprovado": True}, "erro_api": None,
         "passos": 2, "tokens": {"entrada": 1, "saida": 1}},
        {"categoria": "consulta", "veredito": {"aprovado": False}, "erro_api": None,
         "passos": 2, "tokens": {"entrada": 1, "saida": 1}},
        {"categoria": "recusa", "veredito": {"aprovado": False}, "erro_api": "429",
         "passos": 1, "tokens": {"entrada": 0, "saida": 0}},
    ]
    r = resumo(registros)
    assert r["avaliadas"] == 2
    assert r["erros_api_nao_avaliados"] == 1
    assert r["taxa_aprovacao"] == 0.5


def test_perguntas_do_arquivo_tem_formato_valido():
    itens = carregar_perguntas()
    assert len(itens) >= 10
    ids = [i["id"] for i in itens]
    assert len(ids) == len(set(ids))
    for i in itens:
        assert i["contem"] and all(i["contem"]), i["id"]


def test_exige_artigo_cita_titulo_retornado_pela_ferramenta():
    item = {"contem": [["x"]], "ferramentas": ["buscar_artigos"], "exige_artigo": True}
    trace = [{"ferramenta": "buscar_artigos",
              "resultado": {"artigos": [{"titulo": "Ragas: Automated Evaluation of Retrieval"}]}}]
    assert verificar(item, "x. Veja Ragas: Automated Evaluation of Retrieval.", trace, None, None)["aprovado"]
    assert not verificar(item, "x. Um artigo inventado.", trace, None, None)["aprovado"]
