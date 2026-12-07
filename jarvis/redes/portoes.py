"""Portões das redes: o checklist aplicado a cada peça antes de ela chegar ao aprovador.

Cada item vem da pesquisa de 06/11/2026 (NBC PG 01, LGPD, CDC, Guia CONAR e regras das plataformas) e cita a sua base.
Reverificar as fontes ao menos uma vez por mês e, ao mudar uma regra, mudar VERSAO: ela entra no pacote de evidências.

Regra central: o modelo pode acusar um problema (sinalizacoes), mas nada que ele declare libera um item. Lista de
termos é só o primeiro filtro; "dobre sua economia" escapa de B1 e cai em B2, mas paráfrases sempre podem escapar, por
isso a palavra final é de um profissional registrado.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import date
from pathlib import Path

from ..core.privacy import sanitizar
from .cadastro import Cadastro
from .contratos import Natureza, Parecer, Peca, Saida, Verificacao

VERSAO = "2026-11-06"
FONTE_MAX_DIAS = 30  # fonte conferida há mais tempo sobe para o aprovador

BASES = {
    "A1": "NBC PG 01, 4(r); DL 9.295/46, art. 20, p.ú.",
    "A2": "NBC PG 01, 4(r)",
    "A3": "CRC-TO: regra não localizada",
    "A4": "FAQ do CRC-GO",
    "A5": "CDC, art. 36; Guia CONAR, 1.1",
    "B1": "NBC PG 01, 12 e 15(a); NBC PG 100, R115.2",
    "B2": "NBC PG 01, 15(a), 15(c), 5(p); CDC, arts. 30 e 37",
    "B3": "NBC PG 01, 15(b), 16, 18(a)",
    "B4": "FAQ do CRC-GO; NBC PG 01, 12",
    "B5": "NBC PG 01, 13; CDC, arts. 36 p.ú., 38 e 69",
    "B6": "NBC PG 01, 4(b), 5(r), 6(d)",
    "B7": "FAQ do CRC-GO; NBC PG 01, 11 e 14",
    "B8": "NBC PG 01, 11 e 12",
    "C1": "NBC PG 01, 5(o), 6(d); Código Civil, art. 18; LGPD, art. 8º",
    "C2": "FAQ do CRC-GO; Guia CONAR, 1.3.1",
    "C3": "NBC PG 01, 4(c); LGPD, arts. 5º, I, e 12",
    "C4": "NBC PG 01, 4(c)",
    "C5": "LGPD, arts. 33 e 46",
    "C6": "NBC PG 01, 4(e), 5(o); NBC PA 400 a conferir",
    "C7": "NBC PG 300, 330.4A4",
    "D1": "Código Civil, arts. 18 e 20; Súmula 403 do STJ",
    "D2": "Código Civil, arts. 18 e 20; política de anúncios do TikTok",
    "D3": "Guia CONAR, 1.3.1; CDC, art. 37",
    "D4": "NBC PG 01, 5(p), 15(c); diretrizes do TikTok",
    "D5": "Políticas de YouTube, TikTok, Meta e LinkedIn",
    "D6": "Políticas de YouTube e LinkedIn",
    "D7": "Guia ABA, 6.1 (vale para comentários e direct, etapa 4)",
    "D8": "NBC PG 01, 5(u), 6(a); Guia CONAR, 1.3.1",
    "E1": "NBC PG 01, 13; CDC, art. 36, p.ú.",
    "E2": "NBC PG 01, 4(j), 5(m), 5(w)",
    "E3": "CDC, arts. 31 e 37, § 3º",
    "E4": "Modelos de aviso a validar com advogado",
    "F1": "LGPD, arts. 7º, 8º e 33; Guia de Cookies da ANPD",
    "F2": "Guia de Cookies da ANPD",
    "F3": "LGPD, art. 11",
    "F4": "Política de temas sociais da Meta",
    "G1": "Lei 9.610/98, art. 7º",
    "G2": "Lei 9.610/98, art. 11",
    "G3": "Guia CONAR, pp. 14-15; NBC PG 01, 13",
    "SIN": "Sinalização de quem redigiu",
}

# padrões sobre o texto normalizado: minúsculo e sem acento
_ABSOLUTOS = [r"\b[oa] melhor\b", r"\b[oa]s melhores\b", r"\bnumero (1|um)\b", r"\blider(es)?\b", r"\bgarantid[oa]s?\b",
              r"\bgarantimos\b", r"\b100\s*%", r"\bsem risco\b", r"\bimbativel\b", r"\bincomparavel\b"]
_PROMESSAS = [r"\breduza\b", r"\breduzimos\b", r"\bvamos reduzir\b", r"\bdiminua\b", r"\bpague menos\b",
              r"\bdobre\b", r"\bfim da malha\b", r"\bsem multa\b", r"\beconomize\b", r"\beconomia de \d",
              r"\baumente (seu|o) lucro\b", r"\bzer[ae] (seu|sua|o|a)\b", r"\bnunca mais\b",
              r"\brestituicao (rapida|certa)\b"]
_COMPARACOES = [r"\bcontador comum\b", r"\bseu contador (atual|nao)\b", r"\boutr[oa]s (contadores|contabilidades)\b",
                r"\bcontabilidades? (online|tradiciona\w+)\b", r"\bconcorrentes?\b", r"\bmelhor (do )?que\b",
                r"\bmais barat[oa] que\b", r"\bdiferente d[oa]s? (outr|demais)"]
_ALARMES = [r"\bvai acabar\b", r"\bvai quebrar\b", r"\burgente\b", r"\bultima chance\b", r"\bnao perca\b",
            r"\bcorra\b", r"\bperigo\b", r"\bdesesper", r"\bchocante\b", r"\bbomba\b"]
_PROMOCOES = [r"\bdesconto\b", r"\bpromocao\b", r"\bsorteio\b", r"\bso hoje\b", r"\bgratis\b", r"\bblack friday\b",
              r"\b(vagas limitadas|ultimas vagas)\b"]
_AFIRMACOES = [r"\b\d+\s+anos de (mercado|experiencia|atuacao|historia|tradicao)\b",
               r"\bmais de \d+\s*(mil\s+)?(clientes|empresas|anos)\b", r"\b\d+\s*(mil\s+)?clientes\b",
               r"\breferencia em\b", r"\bpremiad[oa]\b", r"\bcertificad[oa]\b"]
_TITULOS = [r"\bespecialista\b", r"\bmestre\b", r"\bdoutora?\b", r"\bperit[oa]\b", r"\bpos[- ]graduad\w*",
            r"\bmba\b", r"\bcnai\b", r"\bauditor independente\b"]
_VALOR_DE_SERVICO = [r"\b(a partir de|por apenas|por so|mensalidade|honorarios? de)\b.{0,20}r\$"]
_PRECO = [r"r\$\s*\d"]
_CASO = [r"\bnoss[oa]s? clientes?\b", r"\bcase\b", r"\bcaso real\b", r"\batendemos\b", r"\brecuperamos\b",
         r"\beconomizamos\b"]
_CONTINGENTE = [r"\bso paga se\b", r"\bhonorarios? (de|por) exito\b", r"\bpercentual do (que|valor) recuper"]
_AUTORIDADE = [r"\breceita federal\b", r"\bsefaz\b", r"\bcrc\b", r"\bgoverno\b", r"\bintimacao\b", r"\bnotificacao\b"]
_TEMA_FISCAL = [r"\blei\b", r"\blc \d", r"\bdecreto\b", r"\bresolucao\b", r"\binstrucao normativa\b", r"\bart\.? \d",
                r"\baliquota", r"\bimposto", r"\btribut", r"\b(icms|iss|ibs|cbs|pis|cofins|irpf|irpj|mei)\b",
                r"\bsimples nacional\b", r"\bprazo\b"]
_ORDENS = [r"\bvoce deve\b", r"\bfaca\b", r"\bnao pague\b", r"\bpague\b", r"\bdeixe de\b", r"\b(nao )?declare\b"]
_PENDENCIAS = [r"\bmodulacao\b", r"\bpendente\b", r"\ba regulamentar\b", r"\baguarda\b", r"\bprojeto de lei\b",
               r"\bpl \d", r"\baliquota de referencia\b"]
_AVISOS = [r"\bnao substitui\b", r"\bcaso a caso\b", r"\bconteudo informativo\b", r"\banalise do seu caso\b"]
_TEMA_SOCIAL = [r"\breforma tributaria\b", r"\bpolitica fiscal\b", r"\beleico?e?s?\b", r"\b(ibs|cbs)\b"]
_RECONHECE_CONTABIL = [r"\bcontab", r"\bcontador", r"\bcontadora", r"\bauditoria\b", r"\bfiscal\b"]
_MARCA_PAGA = [r"#publi\b", r"\bpublicidade\b", r"\bparceria paga\b"]
_MARCA_DE_TERCEIRO = [r"\blogo", r"\bmarca\b", r"\bidentidade visual\b"]


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _achou(padroes: list[str], texto: str) -> str | None:
    """O trecho que casou, para o relatório mostrar onde está o problema."""
    return next((m.group() for p in padroes if (m := re.search(p, texto))), None)


Anota = Callable[[str, Saida, str], None]


def _identificacao(p: Peca, c: Cadastro, t: str, _hoje: date, anota: Anota) -> None:
    if p.natureza is Natureza.OFERTA:
        org = c.organizacao
        for uf in p.jurisdicoes:
            registro = org.registro_crc.get(uf, "")
            if not org.razao_social or not registro:
                anota("A1", Saida.BLOQUEAR, f"Cadastro sem razão social ou registro no CRC de {uf}.")
            elif normalizar(org.razao_social) not in t or normalizar(registro) not in t:
                anota("A1", Saida.BLOQUEAR, f"A peça precisa trazer a razão social e o registro {registro} ({uf}).")
        if not _achou(_RECONHECE_CONTABIL, t):
            anota("A4", Saida.BLOQUEAR, "Não fica claro que é oferta de serviço contábil.")
    if p.assinante:
        quem = c.profissional(p.assinante)
        if quem is None or not quem.completo:
            anota("A2", Saida.BLOQUEAR, f"Assinante {p.assinante!r} sem nome, categoria e CRC no cadastro.")
        elif normalizar(quem.nome) not in t or normalizar(quem.crc) not in t:
            anota("A2", Saida.BLOQUEAR, "A peça assinada precisa trazer o nome e o CRC de quem assina.")
    if "TO" in p.jurisdicoes:
        anota("A3", Saida.ESCALAR, "Confirme se o registro vale em Tocantins.")
    if p.parceiro_pago and not _achou(_MARCA_PAGA, t):
        anota("A5", Saida.BLOQUEAR, "Parceria paga precisa da marca da plataforma ou de #publi em primeiro plano.")


def _tom(p: Peca, c: Cadastro, t: str, _hoje: date, anota: Anota) -> None:
    for item, padroes, motivo in (("B1", _ABSOLUTOS, "Termo absoluto"), ("B2", _PROMESSAS, "Promessa de resultado"),
                                  ("B3", _COMPARACOES, "Comparação com colegas"), ("B4", _ALARMES, "Sensacionalismo")):
        if trecho := _achou(padroes, t):
            anota(item, Saida.BLOQUEAR, f"{motivo}: {trecho!r}.")
    if re.search(r"\bn[º°]\s*1\b", p.texto, re.IGNORECASE):
        anota("B1", Saida.BLOQUEAR, "Termo absoluto: 'nº 1'.")
    if (trecho := _achou(_AFIRMACOES, t)) and not p.provas:
        anota("B5", Saida.BLOQUEAR, f"Afirmação sem prova anexada: {trecho!r}.")
    for prova in p.provas:
        if not prova.arquivo or not Path(prova.arquivo).is_file():
            anota("B5", Saida.BLOQUEAR, f"Prova sem arquivo localizado: {prova.afirmacao!r}.")
        else:
            anota("B5", Saida.REGISTRAR, f"Prova: {prova.afirmacao!r} em {prova.arquivo}.")
    if trecho := _achou(_TITULOS, t):
        quem = c.profissional(p.assinante)
        if quem is None or not any(trecho in normalizar(x) for x in quem.titulos):
            anota("B6", Saida.BLOQUEAR, f"Título {trecho!r} não conferido no cadastro de quem assina.")
    if _achou(_VALOR_DE_SERVICO, t) or (p.natureza is not Natureza.EDUCATIVO and _achou(_PRECO, t)):
        anota("B7", Saida.ESCALAR, "Há preço: confirme o escopo. Em Tocantins, depende da consulta ao CRC-TO.")
    if trecho := _achou(_PROMOCOES, t):
        anota("B8", Saida.ESCALAR, f"Promoção pública depende de consulta ao CRC: {trecho!r}.")


def _clientes(p: Peca, c: Cadastro, t: str, hoje: date, anota: Anota) -> None:
    for id_ in p.clientes_citados:
        a = c.autorizacao(id_)
        if a is None or not a.vale("nome", p.redes, hoje):
            anota("C1", Saida.BLOQUEAR, f"Sem autorização válida e arquivada para o cliente {id_!r}.")
        else:
            anota("C1", Saida.REGISTRAR, f"Autorização {id_} em {a.arquivo}.")
    if p.depoimento_de or "depoimento" in t:
        a = c.autorizacao(p.depoimento_de)
        if a is None or not a.vale("depoimento", p.redes, hoje):
            anota("C2", Saida.BLOQUEAR, "Depoimento sem autorização válida e arquivada.")
    if trecho := _achou(_CASO, t):
        anota("C3", Saida.ESCALAR, f"{trecho!r}: dá para identificar alguém por cidade, atividade, valor ou data?")
        anota("C4", Saida.ESCALAR, "O conteúdo veio de dado tratado para um cliente? Se veio, não pode ser usado.")
    limpo = p.texto
    for contato in c.organizacao.contatos_publicos:
        limpo = limpo.replace(contato, "")
    if sanitizar(limpo) != limpo:
        anota("C5", Saida.BLOQUEAR, "A peça traz CPF, CNPJ, e-mail ou telefone fora dos contatos públicos.")
    if p.clientes_citados and "audit" in t:
        anota("C6", Saida.BLOQUEAR, "Cliente de auditoria não pode ser citado em peça.")
    if _achou(_CONTINGENTE, t) and "audit" in t:
        anota("C7", Saida.BLOQUEAR, "Auditoria com honorário condicionado a resultado.")


def _ia(p: Peca, c: Cadastro, t: str, hoje: date, anota: Anota) -> None:
    for m in p.midias:
        if m.pessoa_real:
            a = c.autorizacao(m.pessoa_real)
            if a is None or not any(a.vale(tipo, p.redes, hoje) for tipo in ("voz", "imagem")):
                anota("D1", Saida.BLOQUEAR, f"Sem termo válido e arquivado para {m.pessoa_real!r}.")
        if m.origem == "ia" and m.realista:
            if not m.pessoa_real:
                anota("D2", Saida.ESCALAR, f"{m.descricao!r}: retrata cliente, autoridade ou figura pública?")
                anota("D3", Saida.ESCALAR, f"{m.descricao!r}: passa por cliente, especialista ou testemunha reais?")
            if not m.rotulada:
                anota("D5", Saida.BLOQUEAR, f"{m.descricao!r}: falta o aviso visível de IA e o rótulo da plataforma.")
        if m.origem == "ia" and _achou(_AUTORIDADE, t + " " + normalizar(m.descricao)):
            anota("D4", Saida.ESCALAR, f"{m.descricao!r}: parece documento ou comunicado oficial?")
        if m.metadados_removidos:
            anota("D6", Saida.BLOQUEAR, f"{m.descricao!r}: os metadados de origem não podem ser retirados.")
        if m.origem == "banco" and not m.licenca:
            anota("G1", Saida.BLOQUEAR, f"{m.descricao!r}: sem licença comprovada.")
        if m.origem == "ia" and _achou(_MARCA_DE_TERCEIRO, normalizar(m.descricao)):
            anota("G2", Saida.ESCALAR, f"{m.descricao!r}: marca feita só por IA pode ficar sem proteção autoral.")
        if m.origem == "ia" and not m.ferramenta:
            anota("G3", Saida.BLOQUEAR, f"{m.descricao!r}: sem ferramenta, versão e prompt para o pacote de evidências.")
    if p.natureza is not Natureza.INSTITUCIONAL:
        quem = c.profissional(p.revisor)
        if quem is None or not quem.completo:
            anota("D8", Saida.BLOQUEAR, "Falta o profissional registrado que revisou o conteúdo.")
        else:
            anota("D8", Saida.REGISTRAR, f"Revisão de {quem.nome}, {quem.crc}.")


def _tributo(p: Peca, _c: Cadastro, t: str, hoje: date, anota: Anota) -> None:
    fiscal = bool(_achou(_TEMA_FISCAL, t))
    if fiscal or p.natureza is Natureza.EDUCATIVO:
        conferidas = [f for f in p.fontes if f.url and f.conferida_em]
        if not conferidas:
            anota("E1", Saida.BLOQUEAR, "Falta fonte oficial com endereço e data de conferência.")
        for f in conferidas:
            if (hoje - f.conferida_em).days > FONTE_MAX_DIAS:
                anota("E1", Saida.ESCALAR, f"{f.referencia}: conferida em {f.conferida_em:%d/%m/%Y}, confira de novo.")
            else:
                anota("E1", Saida.REGISTRAR, f"{f.referencia}, conferida em {f.conferida_em:%d/%m/%Y}: {f.url}")
        if not _achou(_AVISOS, t):
            anota("E4", Saida.ESCALAR, "Sem aviso de que o conteúdo é informativo: o tipo de post pede aviso?")
    if trecho := _achou(_ORDENS, t):
        anota("E2", Saida.ESCALAR, f"{trecho!r} soa como orientação individual: use condições e limites.")
    if (trecho := _achou(_PENDENCIAS, t)) and not p.ressalvas:
        anota("E3", Saida.BLOQUEAR, f"Tema pendente sem ressalva: {trecho!r}.")


def _midia_paga(p: Peca, c: Cadastro, t: str, _hoje: date, anota: Anota) -> None:
    if not p.impulsionada:
        return
    if c.encarregado:
        anota("F1", Saida.ESCALAR, "Usa lista de clientes ou público semelhante? Exige consentimento e o encarregado.")
    else:
        anota("F1", Saida.BLOQUEAR, "Impulsionamento depende de encarregado nomeado no cadastro.")
    anota("F2", Saida.ESCALAR, "Pixel ou tag só depois do aceite, sem caixa pré-marcada.")
    anota("F3", Saida.ESCALAR, "Sem dado sensível na segmentação e sem lista comprada.")
    if trecho := _achou(_TEMA_SOCIAL, t):
        anota("F4", Saida.ESCALAR, f"{trecho!r}: confira a categoria especial antes de impulsionar.")


_ETAPAS = (_identificacao, _tom, _clientes, _ia, _tributo, _midia_paga)


def conferir(peca: Peca, cadastro: Cadastro, hoje: date | None = None) -> Parecer:
    """Aplica o checklist. Determinístico: mesma peça, cadastro e data dão o mesmo parecer."""
    hoje = hoje or date.today()
    verificacoes: list[Verificacao] = []

    def anota(item: str, saida: Saida, motivo: str) -> None:
        verificacoes.append(Verificacao(item=item, saida=saida, motivo=motivo, base=BASES[item]))

    t = normalizar(peca.texto)
    for etapa in _ETAPAS:
        etapa(peca, cadastro, t, hoje, anota)
    for duvida in peca.sinalizacoes:
        anota("SIN", Saida.ESCALAR, duvida)
    anota("G3", Saida.REGISTRAR, f"Checklist {VERSAO} aplicado; o pacote de evidências sai na liberação.")
    return Parecer(versao=VERSAO, hash_peca=peca.hash(), verificacoes=verificacoes)


def relatorio(parecer: Parecer) -> str:
    """Texto curto para o modelo e para o aprovador."""
    linhas = [f"Checklist {parecer.versao}: "
              + ("pode seguir para aprovação." if parecer.pode_aprovar else "BLOQUEADA, corrija antes de aprovar.")]
    for titulo, itens in (("Bloqueios", parecer.bloqueios), ("Decisões do aprovador", parecer.alertas)):
        if itens:
            linhas.append(f"{titulo}:")
            linhas += [f"- {v.item}: {v.motivo} ({v.base})" for v in itens]
    return "\n".join(linhas)
