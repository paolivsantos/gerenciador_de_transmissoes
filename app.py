import base64
import html
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime, time
import streamlit as st

# Configuração da página
st.set_page_config(
    page_title="Gerenciador de Transmissão de Jogos",
    page_icon="📺",
    layout="wide",
)

# Configurações do GitHub
GITHUB_TOKEN = st.secrets.get("GITHUB_TOKEN", "")
GITHUB_REPO = st.secrets.get("GITHUB_REPO", "paolivsantos/gerador-transmissoes-r7")
GITHUB_BRANCH = st.secrets.get("GITHUB_BRANCH", "main")
JSON_FILE_PATH = "estrutura_transmissoes.json"

DEFAULT_DATA = {
    "campeonatos": {},
    "endpoints": {},
    "status_list": ["Próximo Jogo", "Ao Vivo", "Pré-Jogo", "Partida Realizada", "Adiado"]
}


def carregar_do_github():
    """Tenta carregar o JSON direto do repositório do GitHub"""
    if not GITHUB_TOKEN or not GITHUB_REPO:
        return None, None

    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{JSON_FILE_PATH}?ref={GITHUB_BRANCH}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode())
            file_content = base64.b64decode(data["content"]).decode("utf-8")
            return json.loads(file_content), data["sha"]
    except Exception:
        return None, None


def salvar_no_github(dados_dict):
    """Salva (faz commit automático) do JSON diretamente no GitHub"""
    if not GITHUB_TOKEN or not GITHUB_REPO:
        st.warning("Credenciais do GitHub não configuradas. As alterações ficarão apenas na sessão atual.")
        return False

    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{JSON_FILE_PATH}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json"
    }

    _, sha_atual = carregar_do_github()

    json_str = json.dumps(dados_dict, ensure_ascii=False, indent=4)
    content_encoded = base64.b64encode(json_str.encode("utf-8")).decode("utf-8")

    payload = {
        "message": "Atualização automática de transmissões via Streamlit [skip ci]",
        "content": content_encoded,
        "branch": GITHUB_BRANCH
    }
    if sha_atual:
        payload["sha"] = sha_atual

    try:
        data_payload = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data_payload, headers=headers, method="PUT")
        with urllib.request.urlopen(req):
            return True
    except Exception as e:
        st.error(f"Erro ao salvar alteração no GitHub: {e}")
        return False


# Inicialização do estado
if "dados_transmissao" not in st.session_state:
    dados_git, _ = carregar_do_github()
    if dados_git and isinstance(dados_git, dict):
        # Garante que todas as chaves principais existam
        dados_git.setdefault("campeonatos", {})
        dados_git.setdefault("endpoints", {})
        dados_git.setdefault("status_list", DEFAULT_DATA["status_list"].copy())
        st.session_state["dados_transmissao"] = dados_git
    else:
        st.session_state["dados_transmissao"] = {
            "campeonatos": {},
            "endpoints": {},
            "status_list": DEFAULT_DATA["status_list"].copy()
        }

if "ultimo_campeonato_ativo" not in st.session_state:
    chaves = list(st.session_state["dados_transmissao"]["campeonatos"].keys())
    st.session_state["ultimo_campeonato_ativo"] = chaves[-1] if chaves else None


def aplicar_e_sintonizar(novos_dados, ultimo_ativo=None):
    st.session_state["dados_transmissao"] = novos_dados
    if ultimo_ativo is not None:
        st.session_state["ultimo_campeonato_ativo"] = ultimo_ativo
    sucesso_git = salvar_no_github(novos_dados)
    if sucesso_git:
        st.toast("Alteração salva e sincronizada no GitHub!", icon="🚀")
    st.rerun()


dados = st.session_state["dados_transmissao"]
campeonatos = dados["campeonatos"]
endpoints = dados["endpoints"]
status_list = dados["status_list"]

# --- SIDEBAR: RESUMO, BACKUP E IMPORTAÇÃO ---
total_jogos = sum(len(lista) for lista in campeonatos.values())
st.sidebar.subheader("📊 Resumo Geral")
st.sidebar.info(f"🏆 **{len(campeonatos)}** Campeonatos\n\n⚽ **{total_jogos}** Jogos cadastrados\n\n📡 **{len(endpoints)}** Endpoints ativos")

st.sidebar.divider()
st.sidebar.subheader("💾 Backup e Sincronização")
json_str_backup = json.dumps(dados, ensure_ascii=False, indent=4)
st.sidebar.download_button(
    label="📥 Baixar Backup Local (JSON)",
    data=json_str_backup,
    file_name="estrutura_transmissoes.json",
    mime="application/json",
    use_container_width=True,
)

json_file = st.sidebar.file_uploader("Forçar importação de JSON", type=["json"], key="json_uploader")
if json_file is not None:
    if st.sidebar.button("🔄 Substituir Dados pelo Arquivo", use_container_width=True):
        try:
            carregado = json.load(json_file)
            if isinstance(carregado, dict) and "campeonatos" in carregado:
                carregado.setdefault("endpoints", {})
                carregado.setdefault("status_list", DEFAULT_DATA["status_list"].copy())
                chaves_c = list(carregado["campeonatos"].keys())
                aplicar_e_sintonizar(carregado, chaves_c[-1] if chaves_c else None)
            else:
                st.sidebar.error("O arquivo JSON não possui o formato esperado.")
        except Exception as e:
            st.sidebar.error(f"Erro ao ler JSON: {e}")

# --- CABEÇALHO ---
st.title("📺 Gerenciador de Transmissão de Jogos")

# --- ABAS DE ADMINISTRAÇÃO ---
aba_jogos, aba_endpoints, aba_status, aba_html = st.tabs([
    "⚽ Campeonatos e Jogos",
    "📡 Endpoints (Player & Embed)",
    "🏷️ Status",
    "🌐 Exportar Página HTML"
])

# ==============================================================================
# ABA 1: CAMPEONATOS E JOGOS
# ==============================================================================
with aba_jogos:
    st.subheader("🏆 Criar Campeonato")
    col_c1, col_c2 = st.columns([3, 1], vertical_alignment="bottom")
    with col_c1:
        novo_camp = st.text_input("Novo campeonato:", placeholder="Ex: Copa SP 2027", key="input_novo_camp")
    with col_c2:
        if st.button("➕ Adicionar Campeonato", use_container_width=True):
            nome_limpo = novo_camp.strip()
            if nome_limpo:
                if nome_limpo not in campeonatos:
                    novos_dados = json.loads(json.dumps(dados))
                    novos_dados["campeonatos"][nome_limpo] = []
                    aplicar_e_sintonizar(novos_dados, nome_limpo)
                else:
                    st.warning("Este campeonato já existe.")
            else:
                st.error("Digite um nome válido.")

    chaves_camp = list(campeonatos.keys())
    if not chaves_camp:
        st.info("Nenhum campeonato cadastrado ainda. Crie um acima para começar a adicionar jogos.")
    else:
        st.divider()
        default_idx = 0
        if st.session_state["ultimo_campeonato_ativo"] in chaves_camp:
            default_idx = chaves_camp.index(st.session_state["ultimo_campeonato_ativo"])

        camp_sel = st.selectbox("Selecione o Campeonato para gerenciar:", chaves_camp, index=default_idx)
        st.session_state["ultimo_campeonato_ativo"] = camp_sel

        idx_camp = chaves_camp.index(camp_sel)
        with st.expander(f"🛠️ Configurações de '{camp_sel}'", expanded=False):
            col_A, col_B, col_C = st.columns([2, 1, 1], vertical_alignment="bottom")
            with col_A:
                rename_camp = st.text_input("Renomear campeonato:", value=camp_sel, key=f"ren_{camp_sel}")
                if rename_camp.strip() and rename_camp.strip() != camp_sel:
                    novo_n = rename_camp.strip()
                    if novo_n not in campeonatos:
                        novos_dados = json.loads(json.dumps(dados))
                        novos_camps = {}
                        for k, v in novos_dados["campeonatos"].items():
                            novos_camps[novo_n if k == camp_sel else k] = v
                        novos_dados["campeonatos"] = novos_camps
                        aplicar_e_sintonizar(novos_dados, novo_n)
                    else:
                        st.error("Já existe um campeonato com esse nome.")
            with col_B:
                st.write("Ordem:")
                cs1, cs2 = st.columns(2)
                with cs1:
                    if idx_camp > 0 and st.button("⬆️", key=f"up_c_{camp_sel}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        ch = list(novos_dados["campeonatos"].keys())
                        ch[idx_camp], ch[idx_camp - 1] = ch[idx_camp - 1], ch[idx_camp]
                        novos_dados["campeonatos"] = {k: novos_dados["campeonatos"][k] for k in ch}
                        aplicar_e_sintonizar(novos_dados, camp_sel)
                with cs2:
                    if idx_camp < len(chaves_camp) - 1 and st.button("⬇️", key=f"down_c_{camp_sel}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        ch = list(novos_dados["campeonatos"].keys())
                        ch[idx_camp], ch[idx_camp + 1] = ch[idx_camp + 1], ch[idx_camp]
                        novos_dados["campeonatos"] = {k: novos_dados["campeonatos"][k] for k in ch}
                        aplicar_e_sintonizar(novos_dados, camp_sel)
            with col_C:
                if st.button("🗑️ Excluir Campeonato", key=f"del_c_{camp_sel}", use_container_width=True):
                    novos_dados = json.loads(json.dumps(dados))
                    del novos_dados["campeonatos"][camp_sel]
                    restantes = list(novos_dados["campeonatos"].keys())
                    aplicar_e_sintonizar(novos_dados, restantes[-1] if restantes else None)

        # --- FORMULÁRIO DE CADASTRO DE JOGO ---
        st.markdown(f"### ➕ Adicionar Novo Jogo em **{camp_sel}**")

        if not endpoints:
            st.warning("⚠️ Cadastre pelo menos um **Endpoint** na aba *Endpoints (Player & Embed)* para vincular automaticamente a URL e o Embed.")

        with st.container(border=True):
            c_data, c_pre, c_hora, c_status = st.columns([1.2, 1, 1, 1.5])
            with c_data:
                jogo_data = st.date_input("📅 Data do Jogo", value=date.today(), format="DD/MM/YYYY", key="j_data")
            with c_pre:
                jogo_pre = st.time_input("🕒 Pré-Jogo", value=time(15, 30), key="j_pre")
            with c_hora:
                jogo_hora = st.time_input("⚽ Horário do Jogo", value=time(16, 0), key="j_hora")
            with c_status:
                jogo_status = st.selectbox("🏷️ Status", status_list if status_list else ["Sem Status"], key="j_status")

            c_conf, c_pag = st.columns([1.5, 2])
            with c_conf:
                jogo_confronto = st.text_input("⚔️ Confronto (Time A x Time B)", placeholder="Ex: Corinthians x Palmeiras", key="j_conf")
            with c_pag:
                jogo_pagina = st.text_input("🔗 Página (URL para os usuários)", placeholder="https://esportes.r7.com/...", key="j_pag")

            opcoes_endpoint = list(endpoints.keys()) if endpoints else []
            jogo_endpoint = st.selectbox(
                "📡 Endpoint (preenche URL do player e Embed automaticamente)",
                opcoes_endpoint if opcoes_endpoint else ["Nenhum cadastrado"],
                key="j_end"
            )

            # Pré-visualização automática do Endpoint selecionado
            url_auto = ""
            embed_auto = ""
            if opcoes_endpoint and jogo_endpoint in endpoints:
                url_auto = endpoints[jogo_endpoint].get("url_player", "")
                embed_auto = endpoints[jogo_endpoint].get("embed", "")
                st.caption(f"**URL do Player vinculada:** `{url_auto or 'Não definida'}`")
                if embed_auto:
                    with st.expander("Visualizar código Embed vinculado", expanded=False):
                        st.code(embed_auto, language="html")

            if st.button("💾 Salvar Jogo", type="primary", use_container_width=True):
                if not jogo_confronto.strip():
                    st.error("Informe o confronto (Time A x Time B).")
                else:
                    novo_jogo = {
                        "data": jogo_data.strftime("%Y-%m-%d"),
                        "data_br": jogo_data.strftime("%d/%m/%Y"),
                        "confronto": jogo_confronto.strip(),
                        "horario_pre_jogo": jogo_pre.strftime("%H:%M"),
                        "horario_jogo": jogo_hora.strftime("%H:%M"),
                        "endpoint": jogo_endpoint if opcoes_endpoint else "",
                        "url_player": url_auto,
                        "embed": embed_auto,
                        "pagina": jogo_pagina.strip(),
                        "status": jogo_status
                    }
                    novos_dados = json.loads(json.dumps(dados))
                    novos_dados["campeonatos"][camp_sel].append(novo_jogo)
                    # Ordena por data e horário do jogo
                    novos_dados["campeonatos"][camp_sel].sort(
                        key=lambda x: (x.get("data", ""), x.get("horario_jogo", ""))
                    )
                    aplicar_e_sintonizar(novos_dados, camp_sel)

        # --- LISTAGEM E EDIÇÃO RÁPIDA DOS JOGOS ---
        jogos_lista = campeonatos[camp_sel]
        st.markdown(f"### 📋 Jogos Cadastrados ({len(jogos_lista)})")
        if not jogos_lista:
            st.info("Nenhum jogo cadastrado neste campeonato ainda.")
        else:
            for i, j in enumerate(jogos_lista):
                titulo_exp = f"{j.get('data_br', j.get('data', ''))} | {j.get('horario_jogo', '')} — {j.get('confronto', '')}  [{j.get('status', '')}]"
                with st.expander(titulo_exp, expanded=False):
                    col_info1, col_info2 = st.columns([2, 1])
                    with col_info1:
                        st.markdown(
                            f"**Endpoint:** `{j.get('endpoint', '-')}` &nbsp;|&nbsp; "
                            f"**Pré-Jogo:** `{j.get('horario_pre_jogo', '-')}` &nbsp;|&nbsp; "
                            f"**Jogo:** `{j.get('horario_jogo', '-')}`"
                        )
                        if j.get("url_player"):
                            st.markdown(f"**URL do Player:** `{j.get('url_player')}`")
                        if j.get("pagina"):
                            st.markdown(f"**Página:** [{j.get('pagina')}]({j.get('pagina')})")
                    with col_info2:
                        # Alteração rápida de status
                        idx_st = status_list.index(j.get("status")) if j.get("status") in status_list else 0
                        novo_st = st.selectbox(
                            "Atualizar Status:",
                            status_list,
                            index=idx_st,
                            key=f"st_edit_{camp_sel}_{i}"
                        )
                        if novo_st != j.get("status"):
                            novos_dados = json.loads(json.dumps(dados))
                            novos_dados["campeonatos"][camp_sel][i]["status"] = novo_st
                            aplicar_e_sintonizar(novos_dados, camp_sel)

                    if j.get("embed"):
                        st.markdown("**Código Embed (clique no ícone à direita para copiar):**")
                        st.code(j.get("embed"), language="html")

                    if st.button("🗑️ Excluir este jogo", key=f"del_j_{camp_sel}_{i}"):
                        novos_dados = json.loads(json.dumps(dados))
                        novos_dados["campeonatos"][camp_sel].pop(i)
                        aplicar_e_sintonizar(novos_dados, camp_sel)

# ==============================================================================
# ABA 2: ADMINISTRAÇÃO DE ENDPOINTS (URL PLAYER + EMBED)
# ==============================================================================
with aba_endpoints:
    st.subheader("📡 Cadastro de Endpoints")
    st.caption("Cadastre aqui os Endpoints (ex: *Cobertura*, *Copa SP*). Ao selecionar o Endpoint em um jogo, a URL do Player e o código Embed são preenchidos automaticamente.")

    with st.container(border=True):
        ep_nome = st.text_input("Nome do Endpoint:", placeholder="Ex: Cobertura, Copa SP, Paulistão 1", key="ep_nome")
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
                    "embed": ep_embed.strip()
                }
                aplicar_e_sintonizar(novos_dados)

    st.divider()
    st.markdown(f"#### Endpoints Cadastrados ({len(endpoints)})")
    if not endpoints:
        st.info("Nenhum Endpoint cadastrado ainda.")
    else:
        for nome_ep, info_ep in endpoints.items():
            with st.expander(f"📡 {nome_ep}", expanded=False):
                ed_url = st.text_input("URL do Player:", value=info_ep.get("url_player", ""), key=f"ed_url_{nome_ep}")
                ed_emb = st.text_area("Código Embed:", value=info_ep.get("embed", ""), height=120, key=f"ed_emb_{nome_ep}")
                col_ep1, col_ep2 = st.columns(2)
                with col_ep1:
                    if st.button("💾 Atualizar Endpoint", key=f"upd_ep_{nome_ep}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        novos_dados["endpoints"][nome_ep] = {
                            "url_player": ed_url.strip(),
                            "embed": ed_emb.strip()
                        }
                        # Atualiza também os jogos já vinculados a este endpoint
                        for c_k, lista_j in novos_dados["campeonatos"].items():
                            for jj in lista_j:
                                if jj.get("endpoint") == nome_ep:
                                    jj["url_player"] = ed_url.strip()
                                    jj["embed"] = ed_emb.strip()
                        aplicar_e_sintonizar(novos_dados)
                with col_ep2:
                    if st.button("🗑️ Excluir Endpoint", key=f"del_ep_{nome_ep}", use_container_width=True):
                        novos_dados = json.loads(json.dumps(dados))
                        del novos_dados["endpoints"][nome_ep]
                        aplicar_e_sintonizar(novos_dados)

# ==============================================================================
# ABA 3: ADMINISTRAÇÃO DE STATUS
# ==============================================================================
with aba_status:
    st.subheader("🏷️ Gerenciar Status Compartilhados")
    st.caption("Estes status ficarão disponíveis para todos os campeonatos e jogos.")

    col_s1, col_s2 = st.columns([3, 1], vertical_alignment="bottom")
    with col_s1:
        novo_status = st.text_input("Novo status:", placeholder="Ex: Intervalo, Cancelado", key="input_novo_status")
    with col_s2:
        if st.button("➕ Adicionar Status", use_container_width=True):
            s_limpo = novo_status.strip()
            if s_limpo:
                if s_limpo not in status_list:
                    novos_dados = json.loads(json.dumps(dados))
                    novos_dados["status_list"].append(s_limpo)
                    aplicar_e_sintonizar(novos_dados)
                else:
                    st.warning("Este status já existe.")
            else:
                st.error("Digite um nome válido.")

    st.divider()
    for idx_s, s_nome in enumerate(status_list):
        c_st_a, c_st_b = st.columns([4, 1], vertical_alignment="center")
        with c_st_a:
            st.markdown(f"• **{s_nome}**")
        with c_st_b:
            if st.button("🗑️", key=f"del_st_{idx_s}", help=f"Remover '{s_nome}'"):
                novos_dados = json.loads(json.dumps(dados))
                novos_dados["status_list"].pop(idx_s)
                aplicar_e_sintonizar(novos_dados)

# ==============================================================================
# ABA 4: GERAÇÃO DO HTML FINAL (LAYOUT SEMELHANTE AO GERADOR DE IFRAMES)
# ==============================================================================
menu_lateral_html = ""
conteudo_paineis_html = ""
chaves_camp_exp = list(campeonatos.keys())
camp_ativo_padrao = st.session_state["ultimo_campeonato_ativo"] or (chaves_camp_exp[0] if chaves_camp_exp else None)

for c_nome, jogos_c in campeonatos.items():
    safe_id = re.sub(r'[^a-zA-Z0-9]', '_', c_nome).lower()
    is_active = (c_nome == camp_ativo_padrao)
    active_cls = "active" if is_active else ""

    menu_lateral_html += f'<button class="menu-item {active_cls}" onclick="mudarCampeonato(event, \'{safe_id}\')">{html.escape(c_nome)}</button>\n'

    cards_html = ""
    if not jogos_c:
        cards_html = '<p style="color:#888;">Nenhum jogo cadastrado para este campeonato.</p>'
    else:
        for j in jogos_c:
            embed_puro = j.get("embed", "")
            embed_disp = html.escape(embed_puro)
            embed_cop = html.escape(embed_puro, quote=True)
            pagina_url = j.get("pagina", "")
            player_url = j.get("url_player", "")

            link_pagina_html = f'<a href="{html.escape(pagina_url, quote=True)}" target="_blank" class="meta-link">Abrir Página</a>' if pagina_url else '-'
            link_player_html = f'<a href="{html.escape(player_url, quote=True)}" target="_blank" class="meta-link">Abrir Player</a>' if player_url else '-'

            bloco_embed = ""
            if embed_puro:
                bloco_embed = f"""
                <div class="code-box-wrapper">
                    <pre><code>{embed_disp}</code></pre>
                </div>
                <button class="copy-btn" data-code="{embed_cop}" onclick="copiarTexto(this)">Copiar Embed</button>"""

            cards_html += f"""
            <div class="match-card">
                <div class="match-header">
                    <span class="match-title">{html.escape(j.get('confronto', ''))}</span>
                    <span class="status-badge">{html.escape(j.get('status', ''))}</span>
                </div>
                <div class="match-meta">
                    <div><strong>Data:</strong> {html.escape(j.get('data_br', j.get('data', '')))}</div>
                    <div><strong>Pré-Jogo:</strong> {html.escape(j.get('horario_pre_jogo', '-'))}</div>
                    <div><strong>Jogo:</strong> {html.escape(j.get('horario_jogo', '-'))}</div>
                    <div><strong>Endpoint:</strong> {html.escape(j.get('endpoint', '-'))}</div>
                    <div><strong>Player:</strong> {link_player_html}</div>
                    <div><strong>Página:</strong> {link_pagina_html}</div>
                </div>
                {bloco_embed}
            </div>\n"""

    conteudo_paineis_html += f"""
    <div id="{safe_id}" class="championship-panel {active_cls}">
        <h1 class="page-title">{html.escape(c_nome)}</h1>
        {cards_html}
    </div>\n"""

html_pagina_completa = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Central de Transmissões - R7 Esportes</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #0b0b0b;
            color: #ffffff;
            margin: 0;
            padding: 0;
        }}
        .header-container {{
            width: 100%;
            background-color: #000;
            padding: 24px 20px;
            text-align: center;
            border-bottom: 4px solid #137d00;
        }}
        .header-container h1 {{
            margin: 0;
            font-size: 1.6rem;
            text-transform: uppercase;
            letter-spacing: 1px;
        }}
        .main-wrapper {{
            max-width: 1280px;
            margin: 30px auto;
            padding: 0 20px;
            display: flex;
            gap: 30px;
        }}
        .championship-sidebar {{
            width: 280px;
            flex-shrink: 0;
            background: #141414;
            border: 1px solid #222;
            border-radius: 8px;
            padding: 15px;
            height: fit-content;
            position: sticky;
            top: 20px;
        }}
        .sidebar-title {{
            font-size: 0.85rem;
            text-transform: uppercase;
            color: #888;
            margin: 0 0 12px 10px;
            letter-spacing: 0.5px;
        }}
        .menu-item {{
            display: block;
            width: 100%;
            background: transparent;
            color: #ccc;
            border: none;
            text-align: left;
            padding: 12px 15px;
            font-size: 0.95rem;
            font-weight: 600;
            border-radius: 6px;
            cursor: pointer;
            transition: all 0.2s;
            margin-bottom: 4px;
        }}
        .menu-item:hover {{
            background-color: rgba(19, 125, 0, 0.12);
            color: #fff;
        }}
        .menu-item.active {{
            background-color: #137d00;
            color: #fff;
        }}
        .content-area {{
            flex-grow: 1;
            min-width: 0;
        }}
        .championship-panel {{ display: none; }}
        .championship-panel.active {{ display: block; }}
        .page-title {{
            color: #137d00;
            font-size: 1.8rem;
            margin: 0 0 20px 0;
            text-transform: uppercase;
            letter-spacing: 1px;
            border-bottom: 2px solid #137d00;
            padding-bottom: 10px;
        }}
        .match-card {{
            background: #141414;
            border: 1px solid #222;
            border-left: 5px solid #137d00;
            border-radius: 6px;
            margin-bottom: 20px;
            padding: 18px 20px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.5);
        }}
        .match-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            flex-wrap: wrap;
            margin-bottom: 12px;
        }}
        .match-title {{
            font-size: 1.2rem;
            font-weight: 700;
            color: #fff;
        }}
        .status-badge {{
            background: rgba(19, 125, 0, 0.2);
            border: 1px solid #137d00;
            color: #4af626;
            font-size: 0.78rem;
            font-weight: bold;
            padding: 4px 12px;
            border-radius: 20px;
            text-transform: uppercase;
        }}
        .match-meta {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 8px 16px;
            font-size: 0.9rem;
            color: #ccc;
            margin-bottom: 14px;
        }}
        .meta-link {{
            color: #4af626;
            text-decoration: none;
        }}
        .meta-link:hover {{ text-decoration: underline; }}
        .code-box-wrapper {{
            background: #000;
            border: 1px solid #262626;
            border-radius: 4px;
            padding: 12px;
            margin-bottom: 12px;
            max-height: 180px;
            overflow: auto;
        }}
        pre {{ margin: 0; }}
        code {{
            font-family: Consolas, Monaco, monospace;
            color: #4af626;
            font-size: 0.82rem;
            white-space: pre-wrap;
            word-break: break-all;
        }}
        .copy-btn {{
            background-color: #137d00;
            color: #fff;
            border: none;
            padding: 8px 20px;
            font-size: 0.85rem;
            font-weight: bold;
            border-radius: 4px;
            cursor: pointer;
        }}
        .copy-btn:hover {{ background-color: #0f6600; }}
        .copy-btn.copied {{ background-color: #fff; color: #000; }}
        @media (max-width: 820px) {{
            .main-wrapper {{ flex-direction: column; }}
            .championship-sidebar {{ width: 100%; position: static; }}
        }}
    </style>
</head>
<body>
    <header class="header-container">
        <h1>Central de Transmissões</h1>
    </header>
    <div class="main-wrapper">
        <aside class="championship-sidebar">
            <div class="sidebar-title">Campeonatos</div>
            {menu_lateral_html}
        </aside>
        <main class="content-area">
            {conteudo_paineis_html}
        </main>
    </div>
    <script>
        function mudarCampeonato(evt, campId) {{
            document.querySelectorAll('.championship-panel').forEach(p => p.classList.remove('active'));
            document.querySelectorAll('.menu-item').forEach(b => b.classList.remove('active'));
            document.getElementById(campId).classList.add('active');
            evt.currentTarget.classList.add('active');
        }}
        function copiarTexto(btn) {{
            const codigo = btn.getAttribute('data-code');
            navigator.clipboard.writeText(codigo).then(() => {{
                const original = btn.innerText;
                btn.innerText = 'Copiado!';
                btn.classList.add('copied');
                setTimeout(() => {{
                    btn.innerText = original;
                    btn.classList.remove('copied');
                }}, 2000);
            }});
        }}
    </script>
</body>
</html>
"""

with aba_html:
    st.subheader("🌐 Exportar Página HTML para Redatores")
    st.caption("A página abaixo usa o mesmo layout lateral escuro do Gerador de Iframes, com botão de copiar embed em cada jogo.")
    st.download_button(
        label="📥 Baixar HTML Completo (transmissoes.html)",
        data=html_pagina_completa,
        file_name="transmissoes.html",
        mime="text/html",
        type="primary"
    )
    st.components.v1.html(html_pagina_completa, height=650, scrolling=True)
