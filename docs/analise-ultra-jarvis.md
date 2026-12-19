# Trilhum ULTRA e JARVIS · análise de preços, nomes e custos

Feita em 02/11/2026, junto da versão 2.2. Preços de terceiros mudam: confira as fontes antes de decidir. O que é estimativa está marcado como tal.

## Mercado, nomes e custos

Câmbio usado: **R$ 5,50 por US$ 1**. É uma *estimativa*, porque a busca não trouxe a cotação do dia.

### A. Preços de apps semelhantes

| Produto | Preço | Status do dado | Fonte |
|---|---|---|---|
| Estudaqui (planejador, o mais parecido com a Básica) | R$ 14,90/mês · R$ 9,30/mês no trimestral · R$ 6,67/mês no anual | Confirmado na ficha da loja (data não informada) | [App Store](https://apps.apple.com/br/app/estudaqui-seu-plano-de-estudo/id1445700738) |
| Aprovado (módulo de planejamento) | R$ 25,99 (modalidade não clara) | Ficha da loja, possivelmente desatualizada | [App Store](https://apps.apple.com/BR/app/id586767537) |
| QConcursos Pro | R$ 42/mês · cerca de R$ 14,40/mês no anual | **Não confirmado** (sites de cupom) | [Picodi](https://www.picodi.com/br/qconcursos), [Méliuz](https://www.meliuz.com.br/desconto/qconcursos) |
| Gran Cursos (assinatura ilimitada) | R$ 56,90/mês (carrinho oficial, sem data) · R$ 59,90/mês (guia de 2026) | Parcial | [Gran](https://www.grancursosonline.com.br/carrinho/incluir-curso/id/120855), [guiadoscursos](https://guiadoscursos.com/gran-cursos-online-vs-tec-concursos-2026-comparativo-plataformas-concursos-publicos/) |
| Estratégia (Premium) | Promoções de 12× R$ 139 a 159 (vencidas) · R$ 69,90/mês na "completa" (sem data) | Parcial ou antigo | [Estratégia](https://www.estrategiaconcursos.com.br/blog/estrategia-concursos-2026-salario-para-sempre/), [Você Concursado](https://voceconcursado.com.br/blog/estrategia-concursos-e-gran-cursos-partem-para-a-briga-descontos-nas-assinaturas/) |
| OAB 1ª fase (pacotes) | Aprova 10× R$ 24,90 · Gran 12× R$ 29,90 · Legale R$ 839 · CEISC (1ª + 2ª fases) R$ 1.997 | Páginas de venda, mudam com frequência | [Aprova](https://www.aprovaconcursos.com.br/oab), [Gran](https://www.grancursosonline.com.br/cursos/exame-de-ordem-oab/1-fase-oab-48-exame-preparacao-por-questoes-objetivas), [Legale](https://legale.com.br/?p=1878832), [CEISC](https://ceisc.com.br/categorias/planos_oab/) |

Os preços de TEC Concursos, Estudei e Estratégia "ilimitada" em 2026 **não foram encontrados**.

**Sugestão (estimativa minha):**
- **Básica: grátis**, sem login. Alternativa: R$ 9,90/mês.
  - Por quê: cobrar a Básica exigiria login de todos os alunos e quebraria a promessa "sem login".
  - Uma Básica gratuita funciona como porta de entrada para a ULTRA.
  - Se for cobrada, deve ficar abaixo do Estudaqui, porque o Trilhum não tem videoaulas.
- **ULTRA: R$ 29,90/mês ou R$ 239/ano** (cerca de R$ 19,90/mês no anual).
  - Fica acima dos planejadores (R$ 15 a 26) por ter agente e leitura de PDF.
  - Fica bem abaixo das plataformas de conteúdo (R$ 57 a 70).
  - O agente custa menos de R$ 1 por aluno por mês (item C).

### B. Nomes em grego

**Básica:**
1. **Hodós** (ὁδός), "caminho": casa com Trilhum/trilha.
2. **Arché** (ἀρχή), "princípio, começo".
3. **Táxis** (τάξις), "ordem, disciplina".
4. **Áskēsis** (ἄσκησις), "exercício, treino": a raiz de "ascese".
5. **Máthēsis** (μάθησις), "aprendizado".

**ULTRA:**
1. **Kairós** (καιρός), "o momento certo": casa com os alertas.
2. **Aretḗ** (ἀρετή), "excelência".
3. **Télos** (τέλος), "propósito, a meta final".
4. **Prónoia** (πρόνοια), "previdência, antecipar-se".
5. **Hēgemṓn** (ἡγεμών), "guia, quem conduz".

**Evitar:** Nikē, por conflito óbvio de marca, e Mentor, que colide com o seu Mentor.IA.

**Recomendação:** **Trilhum Hodós** (Básica) e **Trilhum Kairós** (ULTRA). Antes, fazer uma busca de anterioridade no INPI, porque "Kairós" é bastante usado em marcas.

### C. JARVIS: custo, margem e arquitetura

**Preços da API**, US$ por milhão de tokens de entrada e saída. Tabela oficial da Anthropic, em cache de 06/10/2026: Haiku 5.5 a 0,10 / 0,50; Sonnet 5.5 a 2 / 10; Opus 5.5 a 4 / 20; Fable 5.1 a 10 / 50.

**WhatsApp** (mensagem utilitária no Brasil): cerca de **US$ 0,0068 por mensagem** a partir de 01/10/2026.
- Várias fontes de terceiros concordam nesse valor; a tabela da Meta precisa ser conferida ([whautomate](https://whautomate.com/whatsapp-business-api-pricing-brazil), [wabaindex](https://wabaindex.com/learn/whatsapp-api-pricing-brazil)).
- Intermediários (BSP) cobram de 15 a 20% a mais ([whapi](https://whapi.cloud/blog/whatsapp-bsp-pricing-hidden-costs-2026)).
- A Z-API custa cerca de R$ 97 por mês por número (dado de terceiros) ([cupomonline](https://cupomonline.com.br/whapi-cloud-vale-a-pena/)).

**Premissas de uso** (*estimativa*):
- 26 dias ativos por mês, com 1 alerta e 6 trocas de mensagem por dia, ou seja, cerca de 190 chamadas por mês;
- por chamada: 4 mil tokens de entrada (3 mil em cache) e 350 tokens de resposta, mais o raciocínio do modelo: Haiku 300, Sonnet 500, Opus 800, Fable 1.500 (no Fable o raciocínio é sempre ligado);
- Router: 60% Haiku, 30% Sonnet, 10% Opus;
- taxas de pagamento e impostos: cerca de 10% (*estimativa*; confira com a sua apuração).

| Plano | Preço | API/mês (típico) | WhatsApp | Margem típica | Usuário 3× mais intenso |
|---|---|---|---|---|---|
| Haiku | R$ 20 | R$ 0,47 | R$ 0,97 | **R$ 16,6 (83%)** | Segura |
| Sonnet | R$ 35 | R$ 11,6 | R$ 0,97 | R$ 18,9 (54%) | **Perto de zero ou negativa** |
| Opus | R$ 50 | R$ 29,5 | R$ 0,97 | R$ 14,5 (29%) | **Negativa (arriscado)** |
| Fable | R$ 75 | R$ 110 | R$ 0,97 | **−R$ 44 (inviável)** | Muito negativa |
| Router | R$ 100 | R$ 6,7 | R$ 0,97 | **R$ 82 (82%)** | Segura |

**Inconsistências do modelo comercial** (aponto, não substituo):
1. **Fable a R$ 75 dá prejuízo já no uso típico.** O Fable custa 2,5 vezes o Opus por token e raciocina sempre, mas está precificado só 1,5 vez acima do plano Opus.
2. **A ordem dos preços não segue o custo.**
   - O Router (R$ 100) custa menos para servir que o plano Sonnet (R$ 35).
   - O plano Opus (R$ 50) custa 4 vezes mais que o Router.
   - Quem paga R$ 50 recebe mais "modelo forte" que quem paga R$ 100.
3. **O teto de cerca de US$ 15/mês é pessoal e não escala.** Ele cobre cerca de 170 alunos Haiku, 7 Sonnet, 2 ou 3 Opus, e não cobre nem 1 Fable. É preciso um teto **por aluno**: uma chave ou workspace por aluno, com limite de gasto.
   - O JARVIS já tem esse mecanismo de teto mensal, hoje para um único usuário. O README diz que o padrão é US$ 30.

**Alternativas viáveis**, sem decidir por você:
- teto mensal de tokens por aluno, com modo economia a 80%, como o JARVIS já faz;
- Fable só como "créditos" avulsos;
- reprecificar o Fable para R$ 150 ou mais;
- ou o Fable no Router só para cerca de 5% das perguntas, como o JARVIS já calibra.

**Chave por aluno e privacidade:**
- **Arquitetura:** uma chave ou workspace por aluno dá controle de gasto e de bloqueio individual, mas exige provisionar e rodar chaves (por enquanto à mão no Console; verificar a automação pela Admin API).
- **Roteamento:** o modelo de cada plano já é configuração do JARVIS.
- **Dados pessoais:**
  - nome, e-mail e WhatsApp nunca vão ao Claude: o JARVIS já mascara CPF e CNPJ e pseudonimiza nomes;
  - o número vai apenas para a Meta, para enviar a mensagem;
  - o feedback inicial é guardado sem identificação;
  - a memória de longo prazo por aluno passa a ser dado pessoal sob a LGPD, com direito de apagar (o Trilhum já tem "Apagar meus dados do servidor").

**Limites do PC local:**
- A API do JARVIS é feita para um usuário só: ouve apenas em `127.0.0.1`, tem uma memória e um registro de gastos.
- Atender alunos exigiria expor o PC à internet por um túnel, o que é um risco de segurança, e mantê-lo ligado 24 horas para os avisos de 30 minutos.
- A voz local (Whisper na GTX 1660 de 6 GB) atende 1 ou 2 conversas ao mesmo tempo. Para alunos, a voz precisa ser a do navegador.
- **Ponto de corte:** serve para um piloto com até cerca de 10 a 20 alunos conhecidos.
- A partir do primeiro aluno pagante com garantia de funcionamento, ou passando de 20 alunos, convém hospedar: Railway ou Cloud Functions, cerca de US$ 5 a 20/mês (*estimativa*).
- O custo de hardware não é o gargalo, porque o Claude roda remoto. O gargalo é disponibilidade e LGPD, com dados de terceiros num PC pessoal.

**ULTRA × JARVIS** (recomendação):
- **Papéis distintos:**
  - o **agente da ULTRA** opera o app: plano, PDF e replanejamento, com Haiku 5.5, a menos de R$ 1 por aluno;
  - o **JARVIS** é o coach: psicologia, constância, WhatsApp e memória longa.
- **JARVIS exige ULTRA**, porque o campo do JARVIS só existe na ULTRA.
- **Combo** com desconto na ULTRA: por exemplo, ULTRA + JARVIS Haiku por R$ 44,90, em vez de R$ 49,90.
- **Alternativas:**
  - incluir o JARVIS Haiku dentro da ULTRA, com custo menor que R$ 1,50: maior conversão, mas desvaloriza o plano de R$ 20;
  - vender os dois de forma totalmente independente: mais simples, mas confuso para o aluno.

---

## Análise do Firebase (como liberar a ULTRA)

**Como o projeto está hoje:**
- O `trilha-estudos-2026` usa só o Hosting; o projeto não tem `functions/` nem regras do Firestore.
- No plano gratuito (Spark), Auth e Firestore funcionam, com cerca de 50 mil MAU no Auth e 50 mil leituras por dia no Firestore. **Cloud Functions exigem o plano Blaze** ([activepieces](https://www.activepieces.com/blog/firebase-pricing-2026-plans-costs-and-free-limits.md), [costbench](https://costbench.com/software/database-as-service/firestore/free-plan/)). A extensão de assinatura com Stripe também exige o Blaze ([Firebase](https://firebase.google.com/products/extensions/firestore-stripe-subscriptions)).

**Recomendação:** usar o Firebase para três coisas: identidade, plano do aluno e o "proxy" do agente.
1. **Login só para quem quer a ULTRA**, por link enviado ao e-mail.
   - Usa a API REST do Identity Toolkit, sem SDK. Assim a CSP `script-src 'self'` continua valendo e o app não cresce.
   - A Básica continua sem login, o que mantém a promessa da página inicial.
2. **Plano gravado no Firestore** em `assinantes/{uid}.plano`.
   - O aluno lê apenas o próprio registro; só o servidor grava (`firestore.rules`).
   - Na largada você libera pelo console do Firebase. Mercado Pago ou Stripe por webhook ficam para depois.
3. **Uma Cloud Function `api`**, servida pelo próprio Hosting na rota `/api/**`. Por estar no mesmo endereço, a CSP não muda.
   - É a única forma de guardar a chave da Anthropic fora do navegador. Fica no Secret Manager.
   - Ela confere o token do Firebase e o plano e aplica um limite de uso por aluno antes de chamar o Claude.
   - **Esta é a única camada nova**, e é indispensável: um site estático não pode carregar a chave.

**Trade-off:** a identidade passa a ficar no Firebase enquanto a sincronização segue no Supabase. Unificar exigiria migrar a sincronização, o que agora seria trabalho e risco sem ganho para o aluno.

**Ações que dependem de você** (eu não crio contas nem digito chaves):
- ativar o Blaze;
- ligar o provedor "Link por e-mail" no Authentication;
- gravar `ANTHROPIC_API_KEY` com `firebase functions:secrets:set`.
