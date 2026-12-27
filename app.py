import base64
from datetime import date, datetime, time
import json
import urllib.error
import urllib.request
import uuid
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

DEFAULT_DATA = {
    "atualizado_em": "",
    "campeonatos": {},
    "campeonatos_meta": {},
    "endpoints": {},
    "status_list": DEFAULT_STATUS_LIST.copy(),
    "historico": [],
}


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

    # Garante metadado de visibilidade e ID único para cada jogo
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
            jogo.setdefault("horario_pos_jogo", "")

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
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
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


def aplicar_e_sintonizar(novos_dados, ultimo_ativo=None, acao="Atualização"):
    agora_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    novos_dados = normalizar_estrutura(novos_dados)
    novos_dados["atualizado_em"] = agora_str
    novos_dados["historico"].insert(0, {"data_hora": agora_str, "acao": acao})
    novos_dados["historico"] = novos_dados["historico"][:200]

    sucesso_git = salvar_no_github(novos_dados, acao_historico=acao)
    if sucesso_git:
        st.session_state["dados_transmissao"] = novos_dados
        if ultimo_ativo is not None:
            st.session_state["ultimo_campeonato_ativo"] = ultimo_ativo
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

# --- ABAS REORGANIZADAS POR ORDEM DE CADASTRO ---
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
    st.caption("Sugestão padrão: **Próximo Jogo** e **Partida Realizada**. Pré-Jogo e Pós-Jogo agora ficam como informações de horário dentro de cada jogo.")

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
                aplicar_e_sintonizar(novos_dados, nome_limpo, acao=f"Criou campeonato '{nome_limpo}'")

    chaves_camp = list(campeonatos.keys())
    if not chaves_camp:
        st.info("Nenhum campeonato cadastrado ainda. Crie um acima para começar.")
    else:
        st.divider()
        default_idx = 0
        if st.session_state["ultimo_campeonato_ativo"] in chaves_camp:
            default_idx = chaves_camp.index(st.session_state["ultimo_campeonato_ativo"])

        format_camp = lambda k: f"👁️ {k}" if campeonatos_meta.get(k, {}).get("visivel", True) else f"🙈 {k} (Oculto)"
        camp_sel = st.selectbox(
            "Selecione o Campeonato para gerenciar:",
            chaves_camp,
            index=default_idx,
            format_func=format_camp,
        )
        st.session_state["ultimo_campeonato_ativo"] = camp_sel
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
                    aplicar_e_sintonizar(novos_dados, camp_sel, acao=f"{acao_txt} campeonato '{camp_sel}'")

            with col_A:
                rename_camp = st.text_input("Renomear campeonato:", value=camp_sel, key=f"ren_{camp_sel}")
                if st.button("✏️ Renomear", key=f"btn_ren_{camp_sel}", use_container_width=True):
                    novo_n = rename_camp.strip()
                    if not novo_n or novo_n == camp_sel:
                        pass
                    elif novo_n in campeonatos:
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
                            novos_dados, novo_n, acao=f"Renomeou campeonato '{camp_sel}' para '{novo_n}'"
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
                        aplicar_e_sintonizar(novos_dados, camp_sel, acao=f"Reordenou campeonato '{camp_sel}'")
                with cs2:
                    if idx_camp < len(chaves_camp) - 1 and st.button("⬇️", key=f"down_c_{camp_sel}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        ch = list(novos_dados["campeonatos"].keys())
                        ch[idx_camp], ch[idx_camp + 1] = ch[idx_camp + 1], ch[idx_camp]
                        novos_dados["campeonatos"] = {k: novos_dados["campeonatos"][k] for k in ch}
                        aplicar_e_sintonizar(novos_dados, camp_sel, acao=f"Reordenou campeonato '{camp_sel}'")

            with col_C:
                if st.button("🗑️ Excluir", key=f"del_c_{camp_sel}", use_container_width=True):
                    novos_dados = json.loads(json.dumps(dados))
                    del novos_dados["campeonatos"][camp_sel]
                    novos_dados["campeonatos_meta"].pop(camp_sel, None)
                    restantes = list(novos_dados["campeonatos"].keys())
                    aplicar_e_sintonizar(
                        novos_dados,
                        restantes[-1] if restantes else None,
                        acao=f"Excluiu campeonato '{camp_sel}'",
                    )

        # Cadastro de NOVO jogo
        st.markdown(f"### ➕ Adicionar Novo Jogo em **{camp_sel}**")
        if not endpoints:
            st.warning("⚠️ Cadastre um **Endpoint** na aba *1️⃣ Endpoints* para vincular URL e Embed automaticamente.")

        with st.container(border=True):
            c_data, c_pre, c_hora, c_pos, c_status = st.columns([1.2, 0.9, 0.9, 0.9, 1.3])
            with c_data:
                jogo_data = st.date_input("📅 Data do Jogo", value=date.today(), format="DD/MM/YYYY", key="j_data")
            with c_pre:
                jogo_pre = st.time_input("🕒 Pré-Jogo", value=time(15, 30), key="j_pre")
            with c_hora:
                jogo_hora = st.time_input("⚽ Jogo", value=time(16, 0), key="j_hora")
            with c_pos:
                jogo_pos = st.time_input("🎙️ Pós-Jogo", value=time(18, 0), key="j_pos")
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
                        "horario_pos_jogo": jogo_pos.strftime("%H:%M"),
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
                    )

        # Listagem e EDIÇÃO IN-PLACE (sem duplicar)
        jogos_lista = campeonatos[camp_sel]
        st.markdown(f"### 📋 Jogos Cadastrados ({len(jogos_lista)})")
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
                    e_data, e_pre, e_hora, e_pos, e_status = st.columns([1.2, 0.9, 0.9, 0.9, 1.3])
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
                    with e_pos:
                        ed_pos = st.time_input(
                            "🎙️ Pós-Jogo",
                            value=_parse_time_str(j.get("horario_pos_jogo"), time(18, 0)),
                            key=f"ed_pos_{j_id}",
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
                                        "horario_pos_jogo": ed_pos.strftime("%H:%M"),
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
    st.subheader("🌐 Arquivo `index.html` para GitHub Pages")
    st.caption("Suba este arquivo na raiz do repositório para refletir ocultação de campeonatos e horário de Pós-Jogo.")

    index_html_template = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Central de Transmissões - R7 Esportes</title>
    <style>
        * { box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #0b0b0b;
            color: #ffffff;
            margin: 0;
            padding: 0;
        }
        .header-container {
            width: 100%;
            background-color: #000;
            padding: 20px;
            text-align: center;
            border-bottom: 4px solid #137d00;
        }
        .header-container h1 { margin: 0; font-size: 1.5rem; text-transform: uppercase; letter-spacing: 1px; }
        .header-meta { margin-top: 8px; display: flex; justify-content: center; align-items: center; gap: 12px; flex-wrap: wrap; }
        .last-update { font-size: 0.82rem; color: #9e9e9e; }
        .refresh-btn {
            background-color: #141414; color: #4af626; border: 1px solid #137d00;
            border-radius: 4px; padding: 4px 12px; font-size: 0.78rem; font-weight: 700; cursor: pointer;
        }
        .main-wrapper { max-width: 1280px; margin: 28px auto; padding: 0 20px; display: flex; gap: 28px; }
        .championship-sidebar {
            width: 270px; flex-shrink: 0; background: #141414; border: 1px solid #222;
            border-radius: 8px; padding: 15px; height: fit-content; position: sticky; top: 20px;
        }
        .sidebar-title { font-size: 0.82rem; text-transform: uppercase; color: #888; margin: 0 0 12px 10px; }
        .menu-item {
            display: block; width: 100%; background: transparent; color: #ccc; border: none;
            text-align: left; padding: 11px 14px; font-size: 0.94rem; font-weight: 600;
            border-radius: 6px; cursor: pointer; margin-bottom: 4px; transition: all 0.2s;
        }
        .menu-item:hover { background-color: rgba(19, 125, 0, 0.14); color: #fff; }
        .menu-item.active { background-color: #137d00; color: #fff; }
        .content-area { flex-grow: 1; min-width: 0; }
        .page-title {
            color: #137d00; font-size: 1.65rem; margin: 0 0 16px 0; text-transform: uppercase;
            border-bottom: 2px solid #137d00; padding-bottom: 10px;
        }
        .filters-bar {
            background: #141414; border: 1px solid #222; border-radius: 6px;
            padding: 12px 14px; margin-bottom: 22px; display: flex; flex-wrap: wrap; gap: 10px;
        }
        .filters-bar input, .filters-bar select {
            background: #0b0b0b; color: #fff; border: 1px solid #333;
            border-radius: 4px; padding: 8px 12px; font-size: 0.88rem;
        }
        .filters-bar input[type="text"] { flex: 1; min-width: 180px; }
        .game-block { margin-bottom: 28px; }
        .game-heading {
            display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap;
            border-left: 4px solid #137d00; padding-left: 12px; margin-bottom: 10px;
        }
        .game-matchup { font-size: 1.35rem; font-weight: 800; text-transform: uppercase; color: #ffffff; }
        .game-date { font-size: 0.95rem; font-weight: 600; color: #9e9e9e; }
        .game-status {
            margin-left: auto; font-size: 0.76rem; font-weight: 700; text-transform: uppercase;
            color: #4af626; background: rgba(19, 125, 0, 0.18); border: 1px solid #137d00;
            padding: 3px 10px; border-radius: 14px;
        }
        .match-card {
            background: #141414; border: 1px solid #222; border-left: 5px solid #137d00;
            border-radius: 6px; padding: 16px 18px; box-shadow: 0 4px 15px rgba(0,0,0,0.45);
        }
        .game-meta-bar {
            display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 0.84rem;
            color: #bdbdbd; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid #232323;
        }
        .game-meta-bar strong { color: #e5e5e5; font-weight: 600; }
        .meta-link { color: #4af626; text-decoration: none; word-break: break-all; }
        .code-box-wrapper {
            background: #050505; border: 1px solid #262626; border-radius: 6px;
            padding: 14px 16px; margin-bottom: 14px; max-height: 220px; overflow: auto;
        }
        pre { margin: 0; }
        code {
            font-family: Consolas, Monaco, "Courier New", monospace;
            color: #4af626; font-size: 0.86rem; line-height: 1.45; white-space: pre-wrap; word-break: break-word;
        }
        .copy-btn {
            background-color: #137d00; color: #fff; border: none; padding: 9px 22px;
            font-size: 0.9rem; font-weight: 700; border-radius: 5px; cursor: pointer;
        }
        .copy-btn.copied { background-color: #fff; color: #000; }
        .empty-msg { color: #888; padding: 20px 0; }
        .error-box {
            background: #1d1010; border: 1px solid #7f1d1d; border-left: 5px solid #ef4444;
            border-radius: 6px; padding: 16px 18px; color: #fecaca; font-size: 0.92rem; line-height: 1.5;
        }
        @media (max-width: 820px) {
            .main-wrapper { flex-direction: column; }
            .championship-sidebar { width: 100%; position: static; }
            .game-status { margin-left: 0; }
        }
    </style>
</head>
<body>
    <header class="header-container">
        <h1>Central de Transmissões</h1>
        <div class="header-meta">
            <div id="lastUpdate" class="last-update">Carregando dados...</div>
            <button type="button" class="refresh-btn" onclick="carregarDados()">Atualizar agora</button>
        </div>
    </header>
    <div class="main-wrapper">
        <aside class="championship-sidebar">
            <div class="sidebar-title">Campeonatos</div>
            <div id="menuCampeonatos"></div>
        </aside>
        <main class="content-area">
            <h1 id="tituloCampeonato" class="page-title">Carregando...</h1>
            <div class="filters-bar">
                <input type="text" id="filtroBusca" placeholder="Buscar por confronto ou endpoint...">
                <select id="filtroStatus"><option value="">Todos os status</option></select>
                <input type="date" id="filtroData">
            </div>
            <div id="listaJogos"></div>
        </main>
    </div>
    <script>
        let dadosGlobais = { campeonatos: {}, campeonatos_meta: {}, status_list: [] };
        let campeonatoAtivo = null;
        const esc = s => String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');

        function popularFiltroStatus() {
            const sel = document.getElementById('filtroStatus');
            const valorAtual = sel.value;
            sel.innerHTML = '<option value="">Todos os status</option>';
            (dadosGlobais.status_list || []).forEach(st => {
                const o = document.createElement('option'); o.value = st; o.textContent = st; sel.appendChild(o);
            });
            if ([...sel.options].some(o => o.value === valorAtual)) sel.value = valorAtual;
        }

        async function carregarDados() {
            const elStatus = document.getElementById('lastUpdate');
            const elLista = document.getElementById('listaJogos');
            try {
                const resp = await fetch(`./estrutura_transmissoes.json?t=${Date.now()}`, { cache: 'no-store' });
                if (!resp.ok) throw new Error(`HTTP ${resp.status} ao ler estrutura_transmissoes.json`);
                const texto = await resp.text();
                if (!texto.trim()) throw new Error('O ficheiro estrutura_transmissoes.json está vazio.');
                dadosGlobais = JSON.parse(texto);
                elStatus.innerText = dadosGlobais.atualizado_em
                    ? `Última atualização: ${dadosGlobais.atualizado_em}`
                    : 'Sincronizado via GitHub';
                popularFiltroStatus();
                renderMenu();
            } catch (e) {
                elStatus.innerText = 'Erro ao carregar dados';
                document.getElementById('tituloCampeonato').innerText = 'Erro de leitura';
                elLista.innerHTML = `<div class="error-box"><strong>Falha ao ler estrutura_transmissoes.json:</strong> ${esc(e.message)}</div>`;
            }
        }

        function renderMenu() {
            const menu = document.getElementById('menuCampeonatos');
            menu.innerHTML = '';
            const meta = dadosGlobais.campeonatos_meta || {};
            const chaves = Object.keys(dadosGlobais.campeonatos || {}).filter(nome => {
                return meta[nome] ? meta[nome].visivel !== false : true;
            });
            if (!chaves.length) {
                document.getElementById('tituloCampeonato').innerText = 'Nenhum campeonato';
                document.getElementById('listaJogos').innerHTML = '<p class="empty-msg">Nenhum campeonato visível no momento.</p>';
                return;
            }
            if (!campeonatoAtivo || !chaves.includes(campeonatoAtivo)) campeonatoAtivo = chaves[chaves.length - 1];
            chaves.forEach(nome => {
                const btn = document.createElement('button');
                btn.className = 'menu-item' + (nome === campeonatoAtivo ? ' active' : '');
                btn.textContent = nome;
                btn.onclick = () => { campeonatoAtivo = nome; renderMenu(); };
                menu.appendChild(btn);
            });
            renderJogos();
        }

        function renderJogos() {
            document.getElementById('tituloCampeonato').innerText = campeonatoAtivo || '';
            const busca = document.getElementById('filtroBusca').value.toLowerCase().trim();
            const status = document.getElementById('filtroStatus').value;
            const dataF = document.getElementById('filtroData').value;
            const jogos = (dadosGlobais.campeonatos[campeonatoAtivo] || []).filter(j => {
                if (busca && !`${j.confronto || ''} ${j.endpoint || ''}`.toLowerCase().includes(busca)) return false;
                if (status && j.status !== status) return false;
                if (dataF && j.data !== dataF) return false;
                return true;
            });
            const container = document.getElementById('listaJogos');
            if (!jogos.length) {
                container.innerHTML = '<p class="empty-msg">Nenhum jogo encontrado.</p>';
                return;
            }
            container.innerHTML = jogos.map(j => `
                <section class="game-block">
                    <div class="game-heading">
                        <span class="game-matchup">${esc(j.confronto)}</span>
                        <span class="game-date">${esc(j.data_br || j.data || '-')}</span>
                        ${j.status ? `<span class="game-status">${esc(j.status)}</span>` : ''}
                    </div>
                    <div class="match-card">
                        <div class="game-meta-bar">
                            <span><strong>Pré-Jogo:</strong> ${esc(j.horario_pre_jogo || '-')}</span>
                            <span><strong>Jogo:</strong> ${esc(j.horario_jogo || '-')}</span>
                            <span><strong>Pós-Jogo:</strong> ${esc(j.horario_pos_jogo || '-')}</span>
                            <span><strong>Player:</strong> ${j.url_player ? `<a href="${esc(j.url_player)}" target="_blank" rel="noopener" class="meta-link">Abrir Player</a>` : '-'}</span>
                            <span><strong>Página:</strong> ${j.pagina ? `<a href="${esc(j.pagina)}" target="_blank" rel="noopener" class="meta-link">Abrir Página</a>` : '-'}</span>
                            ${j.endpoint ? `<span><strong>Endpoint:</strong> ${esc(j.endpoint)}</span>` : ''}
                        </div>
                        ${j.embed ? `<div class="code-box-wrapper"><pre><code>${esc(j.embed)}</code></pre></div><button type="button" class="copy-btn" data-code="${esc(j.embed)}" onclick="copiarTexto(this)">Copiar</button>` : '<span style="color:#888;font-size:0.85rem;">Sem código embed vinculado.</span>'}
                    </div>
                </section>
            `).join('');
        }

        function copiarTexto(btn) {
            navigator.clipboard.writeText(btn.getAttribute('data-code')).then(() => {
                const orig = btn.innerText; btn.innerText = 'Copiado!'; btn.classList.add('copied');
                setTimeout(() => { btn.innerText = orig; btn.classList.remove('copied'); }, 2000);
            });
        }

        document.getElementById('filtroBusca').addEventListener('input', renderJogos);
        document.getElementById('filtroStatus').addEventListener('change', renderJogos);
        document.getElementById('filtroData').addEventListener('change', renderJogos);
        carregarDados();
    </script>
</body>
</html>
"""

    st.download_button(
        label="📥 Baixar index.html atualizado",
        data=index_html_template,
        file_name="index.html",
        mime="text/html",
        type="primary",
    )
    st.code(index_html_template, language="html")
