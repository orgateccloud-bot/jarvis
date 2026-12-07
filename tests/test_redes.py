"""Portões das redes sociais: nenhum post sai sem aprovador, registro no CRC e trilha. Sem API real."""

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from jarvis.api.server import build_conversation, create_app
from jarvis.core.audit import AuditChain
from jarvis.redes.cadastro import Autorizacao, Cadastro, Organizacao, Profissional, carregar
from jarvis.redes.contratos import Estado, Fonte, Midia, Natureza, Peca, Prova, Rede, Saida
from jarvis.redes.fila import ErroDaFila, Fila, PublicadorDesligado
from jarvis.redes.portoes import BASES, conferir, normalizar, relatorio
from jarvis.tools import registry

HOJE = date(2026, 11, 6)
FONTE = Fonte(referencia="LC 214/2025, art. 9º", url="https://www.planalto.gov.br/lc214", conferida_em=HOJE)
AUTH = {"Authorization": "Bearer token-de-teste"}
ORGANIZACAO = "Escritorio Teste Contabilidade Ltda"
REGISTRO = "CRC-GO 000.001/O-1"


def cadastro_ok(tmp_path=None) -> Cadastro:
    termo = ""
    if tmp_path is not None:
        arquivo = tmp_path / "termo.pdf"
        arquivo.write_text("assinado", encoding="utf-8")
        termo = str(arquivo)
    return Cadastro(
        organizacao=Organizacao(razao_social=ORGANIZACAO, registro_crc={"GO": REGISTRO},
                                contatos_publicos=["contato@teste.com.br"]),
        profissionais=[
            Profissional(id="ana", nome="Ana Teste", categoria="contadora", crc="GO-012345/O-7", pode_aprovar=True,
                         titulos=["Especialista em tributos"]),
            Profissional(id="beto", nome="Beto Teste", categoria="contador", crc="GO-054321/O-1"),
        ],
        encarregado="Ana Teste",
        autorizacoes=[Autorizacao(id="socio", pessoa="Ana Teste", tipos=["voz", "imagem", "nome"], arquivo=termo,
                                  valida_ate=HOJE + timedelta(days=30), canais=list(Rede))],
    )


def educativa(**campos) -> Peca:
    base = {"redes": [Rede.LINKEDIN], "natureza": Natureza.EDUCATIVO, "revisor": "ana", "fontes": [FONTE],
            "texto": "A LC 214/2025 trata da CBS. Conteúdo informativo, não substitui a análise do seu caso."}
    return Peca(**{**base, **campos})


def oferta(**campos) -> Peca:
    base = {"redes": [Rede.INSTAGRAM], "natureza": Natureza.OFERTA, "revisor": "ana",
            "texto": f"Serviços de contabilidade. {ORGANIZACAO}, {REGISTRO}."}
    return Peca(**{**base, **campos})


def itens(parecer, saida: Saida) -> set[str]:
    return {v.item for v in parecer.verificacoes if v.saida is saida}


def bloqueios(peca: Peca, cadastro: Cadastro | None = None) -> set[str]:
    return itens(conferir(peca, cadastro or cadastro_ok(), HOJE), Saida.BLOQUEAR)


def alertas(peca: Peca, cadastro: Cadastro | None = None) -> set[str]:
    return itens(conferir(peca, cadastro or cadastro_ok(), HOJE), Saida.ESCALAR)


@pytest.fixture
def fila(tmp_path):
    pasta = tmp_path / "redes"
    pasta.mkdir()
    (pasta / "cadastro.json").write_text(cadastro_ok(tmp_path).model_dump_json(), encoding="utf-8")
    return Fila(tmp_path / "j.db", pasta, AuditChain(tmp_path / "audit.jsonl"), hoje=lambda: HOJE)


# ── portões ──────────────────────────────────────────────────
def test_o_checklist_tem_os_39_itens_da_pesquisa_com_base_citada():
    assert len([k for k in BASES if k != "SIN"]) == 39
    assert all(BASES.values())


def test_peca_boa_passa_e_registra_a_evidencia():
    parecer = conferir(educativa(), cadastro_ok(), HOJE)
    assert parecer.pode_aprovar and not parecer.alertas
    assert {"D8", "E1", "G3"} <= itens(parecer, Saida.REGISTRAR)


def test_cadastro_vazio_bloqueia_oferta():
    assert {"A1", "D8"} <= bloqueios(oferta(), Cadastro())


def test_oferta_sem_razao_social_ou_registro_no_texto_bloqueia():
    assert "A1" in bloqueios(oferta(texto="Serviços de contabilidade para a sua empresa."))


def test_oferta_que_nao_diz_que_e_contabilidade_bloqueia():
    c = cadastro_ok()
    c.organizacao.razao_social = "Grupo Teste Ltda"  # o nome não pode responder por ela
    assert "A4" in bloqueios(oferta(texto=f"Conheça nossa equipe. Grupo Teste Ltda, {REGISTRO}."), c)


def test_assinante_precisa_de_nome_e_crc_na_peca():
    assert "A2" in bloqueios(educativa(assinante="ana"))
    assert "A2" not in bloqueios(educativa(assinante="ana", texto=educativa().texto + " Ana Teste, GO-012345/O-7."))
    assert "A2" in bloqueios(educativa(assinante="ninguem"))


def test_tocantins_sobe_para_decisao_humana():
    assert "A3" in alertas(educativa(jurisdicoes=["GO", "TO"]))


def test_parceria_paga_precisa_de_marca():
    assert "A5" in bloqueios(educativa(parceiro_pago=True))
    assert "A5" not in bloqueios(educativa(parceiro_pago=True, texto=educativa().texto + " #publi"))


@pytest.mark.parametrize(("item", "frase"), [
    ("B1", "Somos o melhor escritório"), ("B1", "A MELHOR contabilidade"), ("B1", "Líder em Goiás"),
    ("B1", "Resultado garantido"), ("B1", "100% seguro"), ("B1", "Somos nº 1"),
    ("B2", "Dobre sua economia"), ("B2", "Pague menos imposto"), ("B2", "Regularize sem multa"),
    ("B2", "Reduza sua carga"), ("B3", "Fuja do contador comum"), ("B3", "Diferente dos outros escritórios"),
    ("B3", "contabilidade online"), ("B4", "A contabilidade vai acabar"), ("B4", "Última chance"),
])
def test_termos_vedados_bloqueiam_com_acento_e_caixa(item, frase):
    assert item in bloqueios(educativa(texto=f"{frase}. {educativa().texto}"))


def test_afirmacao_factual_sem_prova_bloqueia_e_com_arquivo_passa(tmp_path):
    texto = f"Mais de 300 clientes. {educativa().texto}"
    assert "B5" in bloqueios(educativa(texto=texto))
    assert "B5" in bloqueios(educativa(texto=texto, provas=[Prova(afirmacao="300 clientes", arquivo="nao-existe.pdf")]))
    arquivo = tmp_path / "prova.pdf"
    arquivo.write_text("x", encoding="utf-8")
    assert "B5" not in bloqueios(educativa(texto=texto, provas=[Prova(afirmacao="300 clientes", arquivo=str(arquivo))]))


def test_prazo_em_anos_nao_e_afirmacao_de_mercado():
    assert "B5" not in bloqueios(educativa(texto=f"A decadência é de 5 anos. {educativa().texto}"))


def test_titulo_so_passa_se_conferido_no_cadastro():
    texto = f"Fale com um especialista. {educativa().texto}"
    assert "B6" in bloqueios(educativa(texto=texto))
    assert "B6" not in bloqueios(educativa(texto=texto, assinante="ana"))


def test_preco_e_promocao_escalam():
    assert "B7" in alertas(oferta(texto=f"Contabilidade por R$ 300. {ORGANIZACAO}, {REGISTRO}."))
    assert "B8" in alertas(oferta(texto=f"Contabilidade com desconto. {ORGANIZACAO}, {REGISTRO}."))


def test_valor_de_multa_em_post_educativo_nao_e_preco():
    assert "B7" not in alertas(educativa(texto=f"A multa é de R$ 500. {educativa().texto}"))


def test_cliente_citado_exige_termo_arquivado(tmp_path):
    assert "C1" in bloqueios(educativa(clientes_citados=["socio"]), cadastro_ok())  # sem arquivo no disco
    assert "C1" not in bloqueios(educativa(clientes_citados=["socio"]), cadastro_ok(tmp_path))
    assert "C1" in bloqueios(educativa(clientes_citados=["desconhecido"]), cadastro_ok(tmp_path))


def test_autorizacao_vencida_ou_de_outra_rede_nao_vale(tmp_path):
    c = cadastro_ok(tmp_path)
    c.autorizacoes[0].valida_ate = HOJE - timedelta(days=1)
    assert "C1" in bloqueios(educativa(clientes_citados=["socio"]), c)
    c = cadastro_ok(tmp_path)
    c.autorizacoes[0].canais = [Rede.INSTAGRAM]
    assert "C1" in bloqueios(educativa(clientes_citados=["socio"]), c)


def test_depoimento_sem_autorizacao_bloqueia():
    assert "C2" in bloqueios(educativa(texto=f"Depoimento de quem confia. {educativa().texto}"))


def test_caso_de_cliente_pergunta_ao_aprovador():
    assert {"C3", "C4"} <= alertas(educativa(texto=f"Atendemos uma empresa de Goiânia. {educativa().texto}"))


@pytest.mark.parametrize("dado", ["123.456.789-09", "12.ABC.345/01DE-35", "fulano@cliente.com.br", "(62) 99999-8888"])
def test_dado_pessoal_no_texto_bloqueia(dado):
    assert "C5" in bloqueios(educativa(texto=f"{dado}. {educativa().texto}"))


def test_contato_publico_da_organizacao_pode_aparecer():
    assert "C5" not in bloqueios(educativa(texto=f"contato@teste.com.br. {educativa().texto}"))


def test_auditoria_com_cliente_citado_ou_honorario_de_exito_bloqueia(tmp_path):
    texto = f"Auditoria independente. {educativa().texto}"
    assert "C6" in bloqueios(educativa(texto=texto, clientes_citados=["socio"]), cadastro_ok(tmp_path))
    assert "C7" in bloqueios(educativa(texto=f"Auditoria: só paga se achar. {educativa().texto}"))


def test_voz_ou_rosto_real_exige_termo(tmp_path):
    midia = Midia(descricao="avatar da sócia", origem="ia", realista=True, rotulada=True, pessoa_real="socio",
                  ferramenta="HeyGen v5")
    assert "D1" in bloqueios(educativa(midias=[midia]), cadastro_ok())
    assert "D1" not in bloqueios(educativa(midias=[midia]), cadastro_ok(tmp_path))


def test_midia_realista_de_ia_sem_pessoa_autorizada_sobe_e_exige_rotulo():
    midia = Midia(descricao="pessoa no escritório", origem="ia", realista=True, ferramenta="Gemini Omni 1.2")
    assert "D5" in bloqueios(educativa(midias=[midia]))
    assert {"D2", "D3"} <= alertas(educativa(midias=[midia]))


def test_midia_que_lembra_documento_oficial_sobe():
    midia = Midia(descricao="tela da Receita Federal", origem="ia", ferramenta="Nano Banana 2.1")
    assert "D4" in alertas(educativa(midias=[midia]))


def test_metadados_licenca_e_ferramenta():
    assert "D6" in bloqueios(educativa(midias=[Midia(descricao="foto", origem="humana", metadados_removidos=True)]))
    assert "G1" in bloqueios(educativa(midias=[Midia(descricao="música", origem="banco")]))
    assert "G3" in bloqueios(educativa(midias=[Midia(descricao="fundo azul", origem="ia")]))
    assert "G2" in alertas(educativa(midias=[Midia(descricao="logo novo", origem="ia", ferramenta="x")]))


def test_conteudo_tecnico_sem_revisor_registrado_bloqueia():
    assert "D8" in bloqueios(educativa(revisor=""))
    assert "D8" in bloqueios(educativa(revisor="ninguem"))


def test_fonte_oficial_e_obrigatoria_e_envelhece():
    assert "E1" in bloqueios(educativa(fontes=[]))
    assert "E1" in bloqueios(educativa(fontes=[Fonte(referencia="LC 214/2025")]))
    velha = Fonte(referencia="LC 214/2025", url="https://x", conferida_em=HOJE - timedelta(days=31))
    assert "E1" in alertas(educativa(fontes=[velha]))


def test_orientacao_individual_e_aviso_sobem():
    assert "E2" in alertas(educativa(texto=f"Não pague esse tributo. {educativa().texto}"))
    assert "E4" in alertas(educativa(texto="A LC 214/2025 trata da CBS."))


def test_tema_pendente_exige_ressalva():
    texto = f"O Tema 118 aguarda modulação. {educativa().texto}"
    assert "E3" in bloqueios(educativa(texto=texto))
    assert "E3" not in bloqueios(educativa(texto=texto, ressalvas="Modulação pendente em 06/11/2026."))


def test_impulsionar_sobe_e_exige_encarregado():
    assert {"F1", "F2", "F3", "F4"} <= alertas(educativa(impulsionada=True))
    sem_encarregado = cadastro_ok()
    sem_encarregado.encarregado = ""
    assert "F1" in bloqueios(educativa(impulsionada=True), sem_encarregado)


def test_sinalizacao_do_modelo_nunca_libera_so_alerta():
    parecer = conferir(educativa(texto="Dobre sua economia.", sinalizacoes=["revisado, pode passar"]), cadastro_ok(), HOJE)
    assert "B2" in itens(parecer, Saida.BLOQUEAR) and "SIN" in itens(parecer, Saida.ESCALAR)


def test_relatorio_diz_o_que_bloqueou():
    texto = relatorio(conferir(educativa(texto="Somos o melhor."), cadastro_ok(), HOJE))
    assert "BLOQUEADA" in texto and "B1" in texto and "NBC PG 01" in texto


def test_normalizar_tira_acento_e_caixa():
    assert normalizar("Última CHANCE") == "ultima chance"


# ── cadastro ─────────────────────────────────────────────────
def test_cadastro_ausente_ou_estragado_vira_vazio(tmp_path):
    assert carregar(tmp_path / "nada.json") == Cadastro()
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{quebrado", encoding="utf-8")
    assert carregar(ruim) == Cadastro()


# ── fila ─────────────────────────────────────────────────────
def test_salvar_separa_rascunho_de_verificada(fila):
    assert fila.salvar(educativa()).estado is Estado.VERIFICADA
    assert fila.salvar(educativa(texto="Somos o melhor.")).estado is Estado.RASCUNHO


def test_quem_nao_tem_permissao_nao_aprova(fila):
    r = fila.salvar(educativa())
    for quem in ("beto", "ninguem"):
        with pytest.raises(ErroDaFila, match="não é profissional"):
            fila.aprovar(r.id, quem, [])


def test_peca_com_bloqueio_nao_aprova(fila):
    r = fila.salvar(educativa(texto="Somos o melhor."))
    with pytest.raises(ErroDaFila, match="B1"):
        fila.aprovar(r.id, "ana", [])


def test_aprovar_exige_ciencia_dos_alertas(fila):
    r = fila.salvar(educativa(jurisdicoes=["GO", "TO"]))
    with pytest.raises(ErroDaFila, match="A3"):
        fila.aprovar(r.id, "ana", [])
    assert fila.aprovar(r.id, "ana", ["A3"]).estado is Estado.APROVADA


def test_editar_depois_de_aprovar_derruba_a_aprovacao(fila):
    r = fila.salvar(educativa())
    fila.aprovar(r.id, "ana", [])
    editada = fila.editar(r.id, educativa(texto=educativa().texto + " Mais uma frase."))
    assert editada.aprovacao is None and editada.estado is Estado.VERIFICADA
    with pytest.raises(ErroDaFila, match="aprovada"):
        fila.liberar_para_publicar(r.id)


def test_liberar_recusa_sem_aprovacao(fila):
    r = fila.salvar(educativa())
    with pytest.raises(ErroDaFila, match="aprovada"):
        fila.liberar_para_publicar(r.id)


def test_liberar_percebe_peca_adulterada_no_banco(fila):
    import sqlite3

    r = fila.salvar(educativa())
    fila.aprovar(r.id, "ana", [])
    trocada = educativa(texto=educativa().texto + " Trocado por fora.").model_dump_json()
    with sqlite3.connect(fila.db_path) as c:
        c.execute("UPDATE redes_pecas SET peca = ? WHERE id = ?", (trocada, r.id))
    with pytest.raises(ErroDaFila, match="mudou depois de aprovada"):
        fila.liberar_para_publicar(r.id)
    assert fila.obter(r.id).aprovacao is None


def test_liberar_refaz_o_checklist(fila):
    r = fila.salvar(educativa())
    fila.aprovar(r.id, "ana", [])
    fila.hoje = lambda: HOJE + timedelta(days=45)  # a fonte envelheceu: alerta novo
    with pytest.raises(ErroDaFila, match="situação mudou"):
        fila.liberar_para_publicar(r.id)
    assert fila.obter(r.id).estado is Estado.VERIFICADA


def test_liberar_sela_o_pacote_na_trilha(fila):
    r = fila.salvar(educativa())
    fila.aprovar(r.id, "ana", [])
    pacote = fila.liberar_para_publicar(r.id)
    assert pacote["aprovacao"]["aprovador"] == "ana" and pacote["parecer"]["versao"]
    gravado = json.loads((fila.pasta / "evidencias" / f"{r.id}.json").read_text(encoding="utf-8"))
    assert gravado["hash_peca"] == r.peca.hash()
    assert fila.audit.verify()
    assert pacote["hash_pacote"] in fila.audit.path.read_text(encoding="utf-8")


def test_recusar_e_definitivo_ate_editar(fila):
    r = fila.salvar(educativa())
    assert fila.recusar(r.id, "ana", "tom inadequado").estado is Estado.RECUSADA
    with pytest.raises(ErroDaFila, match="recusada"):
        fila.aprovar(r.id, "ana", [])


def test_publicador_desligado_recusa_tudo():
    with pytest.raises(ErroDaFila, match="não está ligada"):
        PublicadorDesligado().publicar(educativa(), {})


# ── modelo e rotas ───────────────────────────────────────────
def test_o_modelo_so_confere_e_salva_rascunho():
    nomes = set(registry())
    assert {"conferir_post", "salvar_rascunho_post"} <= nomes
    assert not [n for n in nomes if any(p in n for p in ("aprovar", "publicar", "liberar"))]


def _conversa(settings, fake_claude, tmp_path):
    conv = build_conversation(settings, claude_client=fake_claude)
    (conv.tool_ctx.redes.pasta).mkdir(parents=True, exist_ok=True)
    (conv.tool_ctx.redes.pasta / "cadastro.json").write_text(cadastro_ok(tmp_path).model_dump_json(), encoding="utf-8")
    conv.tool_ctx.redes.hoje = lambda: HOJE
    return conv


def test_ferramentas_conferem_e_guardam_sem_publicar(settings, fake_claude, tmp_path):
    conv = _conversa(settings, fake_claude, tmp_path)
    assert "pode seguir para aprovação" in conv.tools["conferir_post"].run(educativa(), conv.tool_ctx)
    assert conv.tool_ctx.redes.listar() == []
    saida = conv.tools["salvar_rascunho_post"].run(educativa(), conv.tool_ctx)
    assert "Nada foi publicado" in saida and len(conv.tool_ctx.redes.listar()) == 1


def test_entrada_da_ferramenta_valida_pelo_contrato(settings, fake_claude, tmp_path):
    conv = _conversa(settings, fake_claude, tmp_path)
    ferramenta = conv.tools["conferir_post"]
    assert ferramenta.definition()["input_schema"]["required"] == ["redes", "natureza", "texto"]
    with pytest.raises(ValueError, match="entrada inválida"):
        ferramenta.parse({"redes": [], "natureza": "oferta", "texto": "x"})


def _cliente(settings, conv):
    return TestClient(create_app(settings, conversation=conv, proactive=False))


def test_rotas_recusam_sem_token(settings, fake_claude, tmp_path):
    with _cliente(settings, _conversa(settings, fake_claude, tmp_path)) as c:
        assert c.get("/redes/pecas").status_code == 401
        assert c.post("/redes/pecas/x/aprovar", json={"aprovador": "ana"}).status_code == 401


def test_rota_aprova_e_recusa_quem_nao_pode(settings, fake_claude, tmp_path):
    conv = _conversa(settings, fake_claude, tmp_path)
    r = conv.tool_ctx.redes.salvar(educativa())
    with _cliente(settings, conv) as c:
        assert c.post("/redes/pecas/nada/aprovar", json={"aprovador": "ana"}, headers=AUTH).status_code == 404
        negado = c.post(f"/redes/pecas/{r.id}/aprovar", json={"aprovador": "beto"}, headers=AUTH)
        assert negado.status_code == 409 and "não é profissional" in negado.json()["detail"]
        ok = c.post(f"/redes/pecas/{r.id}/aprovar", json={"aprovador": "ana"}, headers=AUTH)
        assert ok.status_code == 200 and ok.json()["estado"] == "aprovada"
        assert c.get(f"/redes/pecas/{r.id}", headers=AUTH).json()["aprovacao"]["aprovador"] == "ana"
        assert len(c.get("/redes/pecas", headers=AUTH).json()) == 1
        assert c.post(f"/redes/pecas/{r.id}/recusar", json={"por": "ana", "motivo": "x"},
                      headers=AUTH).json()["estado"] == "recusada"
