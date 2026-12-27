import base64
from datetime import date, datetime, time, timedelta, timezone
import json
import urllib.error
import urllib.request
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import streamlit as st

# Configuração da página
st.set_page_config(
    page_title="Gerenciador de Transmissão de Jogos",
    page_icon="📺",
    layout="wide",
)

# Configurações do GitHub (defina nos Secrets do Streamlit)
GITHUB_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GITHUB_REPO = st.secrets.get("GITHUB_REPO", "paolivsantos/gerenciador_de_transmissoes").strip()
GITHUB_BRANCH = st.secrets.get("GITHUB_BRANCH", "main").strip()
JSON_FILE_PATH = "estrutura_transmissoes.json"
HISTORICO_DIR_PATH = "historico"

DEFAULT_STATUS_LIST = ["Próximo Jogo", "Partida Realizada"]


def agora_br():
    try:
        return datetime.now(ZoneInfo("America/Sao_Paulo"))
    except ZoneInfoNotFoundError:
        return datetime.now(timezone(timedelta(hours=-3)))


def _github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "User-Agent": "streamlit-transmissoes-r7",
    }


def _parse_time_str(valor, padrao=time(16, 0)):
    try:
        partes = str(valor).strip().split(":")
        return time(int(partes[0]), int(partes[1]))
    except Exception:
        return padrao


def _parse_date_str(valor, padrao=None):
    try:
        return datetime.strptime(str(valor).strip(), "%Y-%m-%d").date()
    except Exception:
        return padrao or date.today()


def normalizar_estrutura(dados):
    base = {
        "atualizado_em": "",
        "campeonatos": {},
        "campeonatos_meta": {},
        "endpoints": {},
        "status_list": DEFAULT_STATUS_LIST.copy(),
        "historico": [],
    }
    if isinstance(dados, dict):
        base["atualizado_em"] = dados.get("atualizado_em", "")
        base["campeonatos"] = dados.get("campeonatos") if isinstance(dados.get("campeonatos"), dict) else {}
        base["campeonatos_meta"] = (
            dados.get("campeonatos_meta") if isinstance(dados.get("campeonatos_meta"), dict) else {}
        )
        base["endpoints"] = dados.get("endpoints") if isinstance(dados.get("endpoints"), dict) else {}
        if isinstance(dados.get("status_list"), list) and dados["status_list"]:
            base["status_list"] = list(dict.fromkeys(dados["status_list"]))
        if isinstance(dados.get("historico"), list):
            base["historico"] = dados["historico"]

    for nome_camp, lista_jogos in base["campeonatos"].items():
        if nome_camp not in base["campeonatos_meta"]:
            base["campeonatos_meta"][nome_camp] = {"visivel": True}
        elif "visivel" not in base["campeonatos_meta"][nome_camp]:
            base["campeonatos_meta"][nome_camp]["visivel"] = True

        for jogo in lista_jogos:
            if not jogo.get("id"):
                jogo["id"] = str(uuid.uuid4())[:8]
            jogo.setdefault("horario_pre_jogo", "")
            jogo.setdefault("horario_jogo", "")
            jogo.pop("horario_pos_jogo", None)

    return base


def carregar_do_github(caminho_arquivo=JSON_FILE_PATH):
    """Carrega um JSON do repositório no GitHub. Retorna (dados, sha, erro)."""
    if not GITHUB_TOKEN or not GITHUB_REPO:
        return None, None, "Credenciais do GitHub (GITHUB_TOKEN ou GITHUB_REPO) não configuradas."

    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{caminho_arquivo}?ref={GITHUB_BRANCH}"
    req = urllib.request.Request(url, headers=_github_headers())

    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
            file_content = base64.b64decode(data["content"]).decode("utf-8")
            if not file_content.strip():
                return None, data["sha"], None
            return json.loads(file_content), data["sha"], None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, None, None
        corpo = e.read().decode("utf-8", errors="replace")
        return None, None, f"HTTP {e.code} ao ler {caminho_arquivo}: {corpo}"
    except Exception as e:
        return None, None, f"Erro ao ler {caminho_arquivo}: {e}"


def commit_arquivo_github(caminho_arquivo, conteudo_texto, mensagem_commit, sha_atual=None):
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{caminho_arquivo}"
    content_encoded = base64.b64encode(conteudo_texto.encode("utf-8")).decode("utf-8")

    payload = {
        "message": mensagem_commit,
        "content": content_encoded,
        "branch": GITHUB_BRANCH,
    }
    if sha_atual:
        payload["sha"] = sha_atual

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=_github_headers(),
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=20):
        return True


def salvar_no_github(dados_dict, acao_historico="Atualização"):
    if not GITHUB_TOKEN or not GITHUB_REPO:
        st.error("Credenciais do GitHub não configuradas nos Secrets.")
        return False

    try:
        _, sha_atual, err_leitura = carregar_do_github(JSON_FILE_PATH)
        if err_leitura:
            st.error(f"Falha ao obter SHA atual no GitHub: {err_leitura}")
            return False

        json_str = json.dumps(dados_dict, ensure_ascii=False, indent=4)
        commit_arquivo_github(
            JSON_FILE_PATH,
            json_str,
            f"{acao_historico} via Streamlit [skip ci]",
            sha_atual=sha_atual,
        )
    except urllib.error.HTTPError as e:
        corpo = e.read().decode("utf-8", errors="replace")
        st.error(f"GitHub HTTP {e.code} ao salvar '{JSON_FILE_PATH}': {corpo}")
        return False
    except Exception as e:
        st.error(f"Erro ao salvar '{JSON_FILE_PATH}' no GitHub: {e}")
        return False

    # Snapshot em historico/ (isolado)
    try:
        stamp = agora_br().strftime("%Y-%m-%d_%H-%M-%S")
        caminho_snap = f"{HISTORICO_DIR_PATH}/transmissoes_{stamp}.json"
        snapshot = {
            "registrado_em": dados_dict.get("atualizado_em", ""),
            "acao": acao_historico,
            "campeonatos": dados_dict.get("campeonatos", {}),
            "campeonatos_meta": dados_dict.get("campeonatos_meta", {}),
            "endpoints": dados_dict.get("endpoints", {}),
            "status_list": dados_dict.get("status_list", []),
        }
        commit_arquivo_github(
            caminho_snap,
            json.dumps(snapshot, ensure_ascii=False, indent=2),
            f"Snapshot histórico: {acao_historico} [skip ci]",
            sha_atual=None,
        )
    except Exception as e:
        st.warning(f"Arquivo principal salvo, mas o snapshot em '{HISTORICO_DIR_PATH}/' falhou: {e}")

    return True


# Inicialização do estado
if "dados_transmissao" not in st.session_state:
    dados_git, _, err_init = carregar_do_github(JSON_FILE_PATH)
    st.session_state["erro_inicializacao"] = err_init
    st.session_state["dados_transmissao"] = normalizar_estrutura(dados_git)

if "ultimo_campeonato_ativo" not in st.session_state:
    chaves = list(st.session_state["dados_transmissao"]["campeonatos"].keys())
    st.session_state["ultimo_campeonato_ativo"] = chaves[-1] if chaves else None

if "campeonato_confirmado" not in st.session_state:
    st.session_state["campeonato_confirmado"] = None


def aplicar_e_sintonizar(novos_dados, ultimo_ativo=None, acao="Atualização", confirmar_ativo=False):
    agora_str = agora_br().strftime("%d/%m/%Y %H:%M:%S")
    novos_dados = normalizar_estrutura(novos_dados)
    novos_dados["atualizado_em"] = agora_str
    novos_dados["historico"].insert(0, {"data_hora": agora_str, "acao": acao})
    novos_dados["historico"] = novos_dados["historico"][:200]

    sucesso_git = salvar_no_github(novos_dados, acao_historico=acao)
    if sucesso_git:
        st.session_state["dados_transmissao"] = novos_dados
        if ultimo_ativo is not None:
            st.session_state["ultimo_campeonato_ativo"] = ultimo_ativo
            if confirmar_ativo:
                st.session_state["campeonato_confirmado"] = ultimo_ativo
        st.toast("Alteração salva e sincronizada no GitHub!", icon="🚀")
        st.rerun()


dados = st.session_state["dados_transmissao"]
campeonatos = dados["campeonatos"]
campeonatos_meta = dados["campeonatos_meta"]
endpoints = dados["endpoints"]
status_list = dados["status_list"]
historico_log = dados["historico"]

# --- SIDEBAR ---
st.sidebar.subheader("☁️ Conexão GitHub")
if GITHUB_TOKEN and GITHUB_REPO:
    st.sidebar.success(f"Conectado a `{GITHUB_REPO}` ({GITHUB_BRANCH})")
else:
    st.sidebar.error("Secrets `GITHUB_TOKEN` / `GITHUB_REPO` ausentes.")

if st.session_state.get("erro_inicializacao"):
    st.sidebar.error(st.session_state["erro_inicializacao"])

if st.sidebar.button("🔄 Recarregar do GitHub", use_container_width=True):
    dados_git, _, err_reload = carregar_do_github(JSON_FILE_PATH)
    if err_reload:
        st.sidebar.error(err_reload)
    else:
        st.session_state["erro_inicializacao"] = None
        st.session_state["dados_transmissao"] = normalizar_estrutura(dados_git)
        if st.session_state.get("campeonato_confirmado") not in st.session_state["dados_transmissao"]["campeonatos"]:
            st.session_state["campeonato_confirmado"] = None
        st.toast("Dados recarregados do GitHub!", icon="🔄")
        st.rerun()

st.sidebar.divider()
total_jogos = sum(len(lista) for lista in campeonatos.values())
visiveis_count = sum(1 for k in campeonatos if campeonatos_meta.get(k, {}).get("visivel", True))
st.sidebar.subheader("📊 Resumo Geral")
st.sidebar.info(
    f"🏆 **{len(campeonatos)}** Campeonatos ({visiveis_count} visíveis)\n\n"
    f"⚽ **{total_jogos}** Jogos cadastrados\n\n"
    f"📡 **{len(endpoints)}** Endpoints ativos"
)
if dados.get("atualizado_em"):
    st.sidebar.caption(f"Última sync: {dados['atualizado_em']}")

st.sidebar.divider()
st.sidebar.subheader("💾 Backup Local")
st.sidebar.download_button(
    label="📥 Baixar Backup (JSON)",
    data=json.dumps(dados, ensure_ascii=False, indent=4),
    file_name="estrutura_transmissoes.json",
    mime="application/json",
    use_container_width=True,
)

# --- CABEÇALHO ---
st.title("📺 Gerenciador de Transmissão de Jogos")
st.caption("As alterações feitas aqui são enviadas automaticamente para `estrutura_transmissoes.json` no GitHub Pages.")

# --- ABAS ---
aba_endpoints, aba_status, aba_jogos, aba_historico, aba_pages = st.tabs([
    "1️⃣ Endpoints (Player & Embed)",
    "2️⃣ Status",
    "3️⃣ Campeonatos e Jogos",
    "🕒 Histórico",
    "🌐 GitHub Pages (index.html)",
])

# ==============================================================================
# ABA 1: ENDPOINTS
# ==============================================================================
with aba_endpoints:
    st.subheader("📡 Cadastro de Endpoints")
    st.caption("Ao atualizar um Endpoint, os jogos já vinculados a ele também recebem a nova URL do Player e Embed.")

    with st.container(border=True):
        ep_nome = st.text_input("Nome do Endpoint:", placeholder="Ex: Cobertura, Copa SP", key="ep_nome")
        ep_url = st.text_input("URL do Player:", placeholder="https://player.r7.com/...", key="ep_url")
        ep_embed = st.text_area("Código HTML / Embed:", height=140, placeholder="<iframe src='...'></iframe>", key="ep_embed")

        if st.button("➕ Salvar Endpoint", type="primary"):
            nome_limpo = ep_nome.strip()
            if not nome_limpo:
                st.error("Digite o nome do Endpoint.")
            else:
                novos_dados = json.loads(json.dumps(dados))
                novos_dados["endpoints"][nome_limpo] = {
                    "url_player": ep_url.strip(),
                    "embed": ep_embed.strip(),
                }
                aplicar_e_sintonizar(novos_dados, acao=f"Salvou endpoint '{nome_limpo}'")

    st.divider()
    for nome_ep, info_ep in endpoints.items():
        with st.expander(f"📡 {nome_ep}", expanded=False):
            ed_url = st.text_input("URL do Player:", value=info_ep.get("url_player", ""), key=f"ed_url_{nome_ep}")
            ed_emb = st.text_area("Código Embed:", value=info_ep.get("embed", ""), height=120, key=f"ed_emb_{nome_ep}")
            c1, c2 = st.columns(2)
            with c1:
                if st.button("💾 Atualizar Endpoint", key=f"upd_ep_{nome_ep}", use_container_width=True):
                    novos_dados = json.loads(json.dumps(dados))
                    novos_dados["endpoints"][nome_ep] = {
                        "url_player": ed_url.strip(),
                        "embed": ed_emb.strip(),
                    }
                    for lista_j in novos_dados["campeonatos"].values():
                        for jj in lista_j:
                            if jj.get("endpoint") == nome_ep:
                                jj["url_player"] = ed_url.strip()
                                jj["embed"] = ed_emb.strip()
                    aplicar_e_sintonizar(novos_dados, acao=f"Atualizou endpoint '{nome_ep}'")
            with c2:
                if st.button("🗑️ Excluir Endpoint", key=f"del_ep_{nome_ep}", use_container_width=True):
                    novos_dados = json.loads(json.dumps(dados))
                    del novos_dados["endpoints"][nome_ep]
                    aplicar_e_sintonizar(novos_dados, acao=f"Excluiu endpoint '{nome_ep}'")

# ==============================================================================
# ABA 2: STATUS
# ==============================================================================
with aba_status:
    st.subheader("🏷️ Gerenciar Status")
    st.caption("Sugestão padrão: **Próximo Jogo** e **Partida Realizada**.")

    cs1, cs2 = st.columns([3, 1], vertical_alignment="bottom")
    with cs1:
        novo_status = st.text_input("Novo status:", placeholder="Ex: Adiado", key="input_novo_status")
    with cs2:
        if st.button("➕ Adicionar Status", use_container_width=True):
            s_limpo = novo_status.strip()
            if not s_limpo:
                st.error("Digite um nome válido.")
            elif s_limpo in status_list:
                st.warning("Este status já existe.")
            else:
                novos_dados = json.loads(json.dumps(dados))
                novos_dados["status_list"].append(s_limpo)
                aplicar_e_sintonizar(novos_dados, acao=f"Adicionou status '{s_limpo}'")

    st.divider()
    for idx_s, s_nome in enumerate(status_list):
        ca, cb = st.columns([4, 1], vertical_alignment="center")
        with ca:
            st.markdown(f"• **{s_nome}**")
        with cb:
            if st.button("🗑️", key=f"del_st_{idx_s}", help=f"Remover '{s_nome}'"):
                novos_dados = json.loads(json.dumps(dados))
                removido_s = novos_dados["status_list"].pop(idx_s)
                aplicar_e_sintonizar(novos_dados, acao=f"Removeu status '{removido_s}'")

# ==============================================================================
# ABA 3: CAMPEONATOS E JOGOS
# ==============================================================================
with aba_jogos:
    st.subheader("🏆 Criar Campeonato")
    col_c1, col_c2 = st.columns([3, 1], vertical_alignment="bottom")
    with col_c1:
        novo_camp = st.text_input("Novo campeonato:", placeholder="Ex: Copa SP 2027", key="input_novo_camp")
    with col_c2:
        if st.button("➕ Adicionar Campeonato", use_container_width=True):
            nome_limpo = novo_camp.strip()
            if not nome_limpo:
                st.error("Digite um nome válido.")
            elif nome_limpo in campeonatos:
                st.warning("Este campeonato já existe.")
            else:
                novos_dados = json.loads(json.dumps(dados))
                novos_dados["campeonatos"][nome_limpo] = []
                novos_dados["campeonatos_meta"][nome_limpo] = {"visivel": True}
                aplicar_e_sintonizar(
                    novos_dados,
                    nome_limpo,
                    acao=f"Criou campeonato '{nome_limpo}'",
                    confirmar_ativo=True,
                )

    chaves_camp = list(campeonatos.keys())
    if not chaves_camp:
        st.info("Nenhum campeonato cadastrado ainda. Crie um acima para começar.")
    else:
        st.divider()
        st.markdown("### Passo 1 — Escolha e confirme o campeonato")

        default_idx = 0
        candidato_inicial = st.session_state.get("campeonato_confirmado") or st.session_state.get("ultimo_campeonato_ativo")
        if candidato_inicial in chaves_camp:
            default_idx = chaves_camp.index(candidato_inicial)

        format_camp = lambda k: f"👁️ {k}" if campeonatos_meta.get(k, {}).get("visivel", True) else f"🙈 {k} (Oculto)"

        col_sel, col_conf_btn = st.columns([3, 1.2], vertical_alignment="bottom")
        with col_sel:
            camp_sel = st.selectbox(
                "Campeonato alvo:",
                chaves_camp,
                index=default_idx,
                format_func=format_camp,
                key="selectbox_camp_alvo",
            )
        with col_conf_btn:
            if st.button("✅ Confirmar Campeonato", type="primary", use_container_width=True):
                st.session_state["campeonato_confirmado"] = camp_sel
                st.session_state["ultimo_campeonato_ativo"] = camp_sel
                st.rerun()

        camp_confirmado = st.session_state.get("campeonato_confirmado")
        if camp_confirmado not in chaves_camp:
            camp_confirmado = None
            st.session_state["campeonato_confirmado"] = None

        esta_confirmado = camp_confirmado == camp_sel
        qtd_jogos_sel = len(campeonatos.get(camp_sel, []))
        vis_sel = "Visível no front-end" if campeonatos_meta.get(camp_sel, {}).get("visivel", True) else "Oculto no front-end"

        if not esta_confirmado:
            st.warning(
                f"Confirme o campeonato **{camp_sel}** ({qtd_jogos_sel} jogos • {vis_sel}) "
                "para liberar o cadastro e a edição de jogos. Isso evita lançar partidas no campeonato errado."
            )
        else:
            st.success(f"Campeonato confirmado: **{camp_sel}** ({qtd_jogos_sel} jogos • {vis_sel})")

            idx_camp = chaves_camp.index(camp_sel)
            esta_visivel = campeonatos_meta.get(camp_sel, {}).get("visivel", True)

            with st.expander(f"🛠️ Configurações de '{camp_sel}'", expanded=False):
                col_vis, col_A, col_B, col_C = st.columns([1.4, 2, 1, 1], vertical_alignment="bottom")
                with col_vis:
                    novo_vis = st.toggle("Exibir no front-end", value=esta_visivel, key=f"vis_{camp_sel}")
                    if novo_vis != esta_visivel:
                        novos_dados = json.loads(json.dumps(dados))
                        novos_dados["campeonatos_meta"].setdefault(camp_sel, {})["visivel"] = novo_vis
                        acao_txt = "Exibiu" if novo_vis else "Ocultou"
                        aplicar_e_sintonizar(
                            novos_dados,
                            camp_sel,
                            acao=f"{acao_txt} campeonato '{camp_sel}'",
                            confirmar_ativo=True,
                        )

                with col_A:
                    rename_camp = st.text_input("Renomear campeonato:", value=camp_sel, key=f"ren_{camp_sel}")
                    if st.button("✏️ Renomear", key=f"btn_ren_{camp_sel}", use_container_width=True):
                        novo_n = rename_camp.strip()
                        if novo_n and novo_n != camp_sel:
                            if novo_n in campeonatos:
                                st.error("Já existe um campeonato com esse nome.")
                            else:
                                novos_dados = json.loads(json.dumps(dados))
                                novos_dados["campeonatos"] = {
                                    (novo_n if k == camp_sel else k): v
                                    for k, v in novos_dados["campeonatos"].items()
                                }
                                meta_antiga = novos_dados["campeonatos_meta"].pop(camp_sel, {"visivel": True})
                                novos_dados["campeonatos_meta"][novo_n] = meta_antiga
                                aplicar_e_sintonizar(
                                    novos_dados,
                                    novo_n,
                                    acao=f"Renomeou campeonato '{camp_sel}' para '{novo_n}'",
                                    confirmar_ativo=True,
                                )

                with col_B:
                    st.write("Ordem:")
                    cs1, cs2 = st.columns(2)
                    with cs1:
                        if idx_camp > 0 and st.button("⬆️", key=f"up_c_{camp_sel}", use_container_width=True):
                            novos_dados = json.loads(json.dumps(dados))
                            ch = list(novos_dados["campeonatos"].keys())
                            ch[idx_camp], ch[idx_camp - 1] = ch[idx_camp - 1], ch[idx_camp]
                            novos_dados["campeonatos"] = {k: novos_dados["campeonatos"][k] for k in ch}
                            aplicar_e_sintonizar(
                                novos_dados,
                                camp_sel,
                                acao=f"Reordenou campeonato '{camp_sel}'",
                                confirmar_ativo=True,
                            )
                    with cs2:
                        if idx_camp < len(chaves_camp) - 1 and st.button("⬇️", key=f"down_c_{camp_sel}", use_container_width=True):
                            novos_dados = json.loads(json.dumps(dados))
                            ch = list(novos_dados["campeonatos"].keys())
                            ch[idx_camp], ch[idx_camp + 1] = ch[idx_camp + 1], ch[idx_camp]
                            novos_dados["campeonatos"] = {k: novos_dados["campeonatos"][k] for k in ch}
                            aplicar_e_sintonizar(
                                novos_dados,
                                camp_sel,
                                acao=f"Reordenou campeonato '{camp_sel}'",
                                confirmar_ativo=True,
                            )

                with col_C:
                    if st.button("🗑️ Excluir", key=f"del_c_{camp_sel}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        del novos_dados["campeonatos"][camp_sel]
                        novos_dados["campeonatos_meta"].pop(camp_sel, None)
                        restantes = list(novos_dados["campeonatos"].keys())
                        st.session_state["campeonato_confirmado"] = None
                        aplicar_e_sintonizar(
                            novos_dados,
                            restantes[-1] if restantes else None,
                            acao=f"Excluiu campeonato '{camp_sel}'",
                        )

            # Passo 2: Cadastro de NOVO jogo (somente após confirmar)
            st.markdown(f"### Passo 2 — Adicionar Novo Jogo em **{camp_sel}**")
            if not endpoints:
                st.warning("⚠️ Cadastre um **Endpoint** na aba *1️⃣ Endpoints* para vincular URL e Embed automaticamente.")

            with st.container(border=True):
                c_data, c_pre, c_hora, c_status = st.columns([1.3, 1, 1, 1.4])
                with c_data:
                    jogo_data = st.date_input("📅 Data do Jogo", value=date.today(), format="DD/MM/YYYY", key="j_data")
                with c_pre:
                    jogo_pre = st.time_input("🕒 Pré-Jogo", value=time(15, 30), key="j_pre")
                with c_hora:
                    jogo_hora = st.time_input("⚽ Jogo", value=time(16, 0), key="j_hora")
                with c_status:
                    jogo_status = st.selectbox("🏷️ Status", status_list if status_list else ["Próximo Jogo"], key="j_status")

                c_conf, c_pag = st.columns([1.5, 2])
                with c_conf:
                    jogo_confronto = st.text_input("⚔️ Confronto (Time A x Time B)", placeholder="Ex: Corinthians x Cerrado-GO", key="j_conf")
                with c_pag:
                    jogo_pagina = st.text_input("🔗 Página (URL para os usuários)", placeholder="https://esportes.r7.com/...", key="j_pag")

                opcoes_endpoint = list(endpoints.keys()) if endpoints else []
                jogo_endpoint = st.selectbox(
                    "📡 Endpoint (preenche URL do player e Embed automaticamente)",
                    opcoes_endpoint if opcoes_endpoint else ["Nenhum cadastrado"],
                    key="j_end",
                )

                url_auto = endpoints[jogo_endpoint].get("url_player", "") if opcoes_endpoint and jogo_endpoint in endpoints else ""
                embed_auto = endpoints[jogo_endpoint].get("embed", "") if opcoes_endpoint and jogo_endpoint in endpoints else ""
                if opcoes_endpoint:
                    st.caption(f"**URL do Player vinculada:** `{url_auto or 'Não definida'}`")

                if st.button("➕ Adicionar Jogo", type="primary", use_container_width=True):
                    if not jogo_confronto.strip():
                        st.error("Informe o confronto (Time A x Time B).")
                    else:
                        novo_jogo = {
                            "id": str(uuid.uuid4())[:8],
                            "data": jogo_data.strftime("%Y-%m-%d"),
                            "data_br": jogo_data.strftime("%d/%m/%Y"),
                            "confronto": jogo_confronto.strip(),
                            "horario_pre_jogo": jogo_pre.strftime("%H:%M"),
                            "horario_jogo": jogo_hora.strftime("%H:%M"),
                            "endpoint": jogo_endpoint if opcoes_endpoint else "",
                            "url_player": url_auto,
                            "embed": embed_auto,
                            "pagina": jogo_pagina.strip(),
                            "status": jogo_status,
                        }
                        novos_dados = json.loads(json.dumps(dados))
                        novos_dados["campeonatos"][camp_sel].append(novo_jogo)
                        novos_dados["campeonatos"][camp_sel].sort(
                            key=lambda x: (x.get("data", ""), x.get("horario_jogo", ""))
                        )
                        aplicar_e_sintonizar(
                            novos_dados,
                            camp_sel,
                            acao=f"Adicionou jogo '{jogo_confronto.strip()}' em '{camp_sel}'",
                            confirmar_ativo=True,
                        )

            # Listagem e EDIÇÃO IN-PLACE
            jogos_lista = campeonatos[camp_sel]
            st.markdown(f"### 📋 Jogos Cadastrados em **{camp_sel}** ({len(jogos_lista)})")
            if not jogos_lista:
                st.info("Nenhum jogo cadastrado neste campeonato ainda.")
            else:
                for i, j in enumerate(jogos_lista):
                    j_id = j.get("id", f"idx_{i}")
                    titulo_exp = (
                        f"{j.get('data_br', j.get('data', ''))} | {j.get('horario_jogo', '')} — "
                        f"{j.get('confronto', '')}  [{j.get('status', '')}]"
                    )
                    with st.expander(titulo_exp, expanded=False):
                        e_data, e_pre, e_hora, e_status = st.columns([1.3, 1, 1, 1.4])
                        with e_data:
                            ed_data = st.date_input(
                                "📅 Data",
                                value=_parse_date_str(j.get("data")),
                                format="DD/MM/YYYY",
                                key=f"ed_data_{j_id}",
                            )
                        with e_pre:
                            ed_pre = st.time_input(
                                "🕒 Pré-Jogo",
                                value=_parse_time_str(j.get("horario_pre_jogo"), time(15, 30)),
                                key=f"ed_pre_{j_id}",
                            )
                        with e_hora:
                            ed_hora = st.time_input(
                                "⚽ Jogo",
                                value=_parse_time_str(j.get("horario_jogo"), time(16, 0)),
                                key=f"ed_hora_{j_id}",
                            )
                        with e_status:
                            idx_st = status_list.index(j.get("status")) if j.get("status") in status_list else 0
                            ed_status = st.selectbox("🏷️ Status", status_list, index=idx_st, key=f"ed_st_{j_id}")

                        e_conf, e_pag = st.columns([1.5, 2])
                        with e_conf:
                            ed_conf = st.text_input("⚔️ Confronto", value=j.get("confronto", ""), key=f"ed_conf_{j_id}")
                        with e_pag:
                            ed_pag = st.text_input("🔗 Página", value=j.get("pagina", ""), key=f"ed_pag_{j_id}")

                        op_ep = list(endpoints.keys()) if endpoints else []
                        if op_ep:
                            idx_ep = op_ep.index(j.get("endpoint")) if j.get("endpoint") in op_ep else 0
                            ed_ep = st.selectbox("📡 Endpoint", op_ep, index=idx_ep, key=f"ed_ep_{j_id}")
                            ed_url = endpoints[ed_ep].get("url_player", "")
                            ed_emb = endpoints[ed_ep].get("embed", "")
                        else:
                            ed_ep = j.get("endpoint", "")
                            ed_url = j.get("url_player", "")
                            ed_emb = j.get("embed", "")

                        col_b1, col_b2 = st.columns([2, 1])
                        with col_b1:
                            if st.button("💾 Salvar Alterações (Atualizar este jogo)", key=f"save_j_{j_id}", type="primary", use_container_width=True):
                                novos_dados = json.loads(json.dumps(dados))
                                alvo = novos_dados["campeonatos"][camp_sel]
                                for idx_item, item in enumerate(alvo):
                                    if item.get("id") == j_id:
                                        alvo[idx_item] = {
                                            "id": j_id,
                                            "data": ed_data.strftime("%Y-%m-%d"),
                                            "data_br": ed_data.strftime("%d/%m/%Y"),
                                            "confronto": ed_conf.strip(),
                                            "horario_pre_jogo": ed_pre.strftime("%H:%M"),
                                            "horario_jogo": ed_hora.strftime("%H:%M"),
                                            "endpoint": ed_ep,
                                            "url_player": ed_url,
                                            "embed": ed_emb,
                                            "pagina": ed_pag.strip(),
                                            "status": ed_status,
                                        }
                                        break
                                alvo.sort(key=lambda x: (x.get("data", ""), x.get("horario_jogo", "")))
                                aplicar_e_sintonizar(
                                    novos_dados,
                                    camp_sel,
                                    acao=f"Atualizou jogo '{ed_conf.strip()}' em '{camp_sel}'",
                                    confirmar_ativo=True,
                                )
                        with col_b2:
                            if st.button("🗑️ Excluir", key=f"del_j_{j_id}", use_container_width=True):
                                novos_dados = json.loads(json.dumps(dados))
                                novos_dados["campeonatos"][camp_sel] = [
                                    item for item in novos_dados["campeonatos"][camp_sel] if item.get("id") != j_id
                                ]
                                aplicar_e_sintonizar(
                                    novos_dados,
                                    camp_sel,
                                    acao=f"Removeu jogo '{j.get('confronto', '')}' de '{camp_sel}'",
                                    confirmar_ativo=True,
                                )

# ==============================================================================
# ABA 4: HISTÓRICO
# ==============================================================================
with aba_historico:
    st.subheader("🕒 Registro de Alterações")
    if not historico_log:
        st.info("Nenhuma alteração registrada ainda.")
    else:
        for item in historico_log[:50]:
            st.markdown(f"- **`{item.get('data_hora', '')}`** — {item.get('acao', '')}")

# ==============================================================================
# ABA 5: GITHUB PAGES (index.html)
# ==============================================================================
with aba_pages:
    st.subheader("🌐 GitHub Pages")
    st.info(
        "O `index.html` é mantido diretamente na raiz do repositório e lê `estrutura_transmissoes.json` "
        "dinamicamente. Não é necessário regenerar ou re-embedar a cada alteração de jogo."
    )
