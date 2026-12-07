"""Token do grupo de Autenticação (RS256 + JWKS) e do kit (HS256), D25."""

import base64
import hashlib
import hmac
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from comum import auth
from comum.erros import Problema

CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OUTRA_CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = "chave-de-teste"
SEGREDO = "segredo-de-teste-com-mais-de-32-caracteres"


class JwksFalso:
    """Faz o papel do /.well-known/jwks.json: só conhece o KID."""

    def get_signing_key(self, kid):
        if kid != KID:
            raise jwt.PyJWKClientError(f"kid desconhecido: {kid}")
        return type("Chave", (), {"key": CHAVE.public_key()})()


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "RS256")
    monkeypatch.setenv("JWT_SECRET_KEY", SEGREDO)
    monkeypatch.setattr(auth, "_cliente_jwks", lambda url: JwksFalso())


def token_da_autenticacao(chave=CHAVE, kid=KID, segundos=3600, **claims):
    agora = int(time.time())
    # Claims do Identity-Service (TokenIssuer.cs) depois do switch-context.
    base = {"sub": "usr-7", "iss": "identity-service", "aud": "b2b-platform", "platform_role": "NONE",
            "view_mode": "SINGLE", "group_id": "grupo-1", "tenant_id": "emp-34", "allowed_tenants": ["emp-34"],
            "active_scope": "BUYER", "roles": [], "permissions": [], "iat": agora, "exp": agora + segundos}
    base |= claims
    return jwt.encode({k: v for k, v in base.items() if v is not ...}, chave, algorithm="RS256",
                      headers={"kid": kid} if kid else None)


def codigo(token: str) -> tuple[int, str]:
    with pytest.raises(Problema) as erro:
        auth.decodificar(token)
    return erro.value.status, erro.value.codigo


@pytest.mark.parametrize("escopo, perfil", [("BUYER", "comprador"), ("SUPPLIER", "fornecedor"),
                                            ("CARRIER", "transportadora")])
def test_escopo_da_autenticacao_vira_perfil_do_modulo(escopo, perfil):
    usuario = auth.decodificar(token_da_autenticacao(active_scope=escopo))
    assert usuario == auth.Usuario(id="usr-7", empresa_id="emp-34", perfil=perfil)


def test_permissao_logistica_admin_vira_admin():
    usuario = auth.decodificar(token_da_autenticacao(active_scope="TENANT_ADMIN", permissions=["logistica:admin"]))
    assert usuario.admin


def test_tenant_admin_sem_a_permissao_nao_usa_o_modulo():
    assert codigo(token_da_autenticacao(active_scope="TENANT_ADMIN")) == (403, "PERFIL_NAO_PERMITIDO")


def test_escopo_desconhecido_ou_em_minusculas():
    assert codigo(token_da_autenticacao(active_scope="GERENTE")) == (403, "PERFIL_AUSENTE")
    assert codigo(token_da_autenticacao(active_scope="buyer")) == (403, "PERFIL_AUSENTE")


def test_administrador_da_plataforma_vira_admin_mesmo_sem_empresa():
    assert auth.decodificar(token_da_autenticacao(platform_role="PLATFORM_ADMIN", active_scope="TENANT_ADMIN")).admin
    admin = auth.decodificar(token_da_autenticacao(platform_role="PLATFORM_ADMIN", view_mode="NONE", group_id=None,
                                                   tenant_id=None, allowed_tenants=[], active_scope=None))
    assert admin == auth.Usuario(id="usr-7", empresa_id=None, perfil="admin")


def test_agente_de_suporte_nao_e_admin():
    assert codigo(token_da_autenticacao(platform_role="SUPPORT_AGENT", active_scope="TENANT_ADMIN")) == (
        403, "PERFIL_NAO_PERMITIDO")


@pytest.mark.parametrize("caso, claims", [
    ("token do login (view_mode NONE)", dict(view_mode="NONE", group_id=None, tenant_id=None, allowed_tenants=[],
                                              active_scope=None)),
    ("visão de grupo (MACRO_GROUP)", dict(view_mode="MACRO_GROUP", tenant_id=None, allowed_tenants=["a", "b"])),
    ("sem empresa", dict(tenant_id="")),
])
def test_sem_contexto_escolhido(caso, claims):
    assert codigo(token_da_autenticacao(**claims)) == (403, "CONTEXTO_NAO_SELECIONADO"), caso


@pytest.mark.parametrize("caso, claims", [
    ("outra audiência", dict(aud="outro-sistema")),
    ("sem audiência", dict(aud=...)),
    ("outro emissor", dict(iss="servico-falso")),
    ("sem emissor", dict(iss=...)),
])
def test_emissor_e_audiencia_sao_conferidos(caso, claims):
    # O Identity-Service manda iss "identity-service" e aud "b2b-platform".
    assert codigo(token_da_autenticacao(**claims)) == (401, "TOKEN_INVALIDO"), caso


def test_emissor_e_audiencia_vem_da_configuracao(monkeypatch):
    monkeypatch.setenv("JWT_ISSUER", "auth-homologacao")
    monkeypatch.setenv("JWT_AUDIENCE", "portal-homologacao")
    assert auth.decodificar(token_da_autenticacao(iss="auth-homologacao", aud="portal-homologacao")).perfil == "comprador"
    assert codigo(token_da_autenticacao()) == (401, "TOKEN_INVALIDO")


@pytest.mark.parametrize("caso, token", [
    ("assinado com outra chave", lambda: token_da_autenticacao(chave=OUTRA_CHAVE)),
    ("kid desconhecido", lambda: token_da_autenticacao(kid="outra")),
    ("sem kid", lambda: token_da_autenticacao(kid=None)),
    ("HS256 no lugar de RS256", lambda: jwt.encode({"sub": "u", "tenant_id": "e", "active_scope": "BUYER",
                                                     "exp": int(time.time()) + 60}, SEGREDO, algorithm="HS256",
                                                    headers={"kid": KID})),
    ("malformado", lambda: "nao-e-um-token"),
])
def test_token_invalido(caso, token):
    assert codigo(token()) == (401, "TOKEN_INVALIDO"), caso


def test_token_expirado():
    assert codigo(token_da_autenticacao(segundos=-auth.TOLERANCIA_PADRAO - 10)) == (401, "TOKEN_EXPIRADO")


def test_relogio_do_identity_adiantado_e_tolerado():
    # Teste com o Identity real (07/12): o Docker estava 4 s atrás, e o token, usado logo
    # depois do login, parecia emitido no futuro (iat) e era recusado.
    agora = int(time.time())
    token = token_da_autenticacao(iat=agora + 5)
    assert auth.decodificar(token).perfil == "comprador"
    # Expirado há pouco (dentro da tolerância) ainda vale; além dela, não.
    assert auth.decodificar(token_da_autenticacao(segundos=-5)).perfil == "comprador"


def test_tolerancia_vem_da_configuracao(monkeypatch):
    monkeypatch.setenv("JWT_TOLERANCIA_SEGUNDOS", "0")
    assert codigo(token_da_autenticacao(iat=int(time.time()) + 5)) == (401, "TOKEN_INVALIDO")
    assert codigo(token_da_autenticacao(segundos=-5)) == (401, "TOKEN_EXPIRADO")


def test_jwks_fora_do_ar(monkeypatch):
    class JwksForaDoAr:
        def get_signing_key(self, kid):
            raise jwt.PyJWKClientConnectionError("conexão recusada")
    monkeypatch.setattr(auth, "_cliente_jwks", lambda url: JwksForaDoAr())
    assert codigo(token_da_autenticacao()) == (503, "AUTENTICACAO_INDISPONIVEL")


class JwksForaDoAr:
    def get_signing_key(self, kid):
        raise jwt.PyJWKClientConnectionError("502 Bad Gateway")


class JwksSemOKid:
    def get_signing_key(self, kid):
        raise jwt.PyJWKClientError(f"kid desconhecido: {kid}")


def jwks_por_endereco(monkeypatch, **por_url):
    monkeypatch.setenv("AUTH_JWKS_URL", ", ".join(por_url))
    monkeypatch.setattr(auth, "_cliente_jwks", lambda url: por_url[url])


def sem_variaveis_de_jwks(monkeypatch):
    for nome in ("AUTH_JWKS_URL", "JWT_JWKS_URL", "JWKS_URL"):
        monkeypatch.delenv(nome, raising=False)


def test_padrao_tenta_o_gateway_e_depois_o_servidor_da_autenticacao(monkeypatch):
    sem_variaveis_de_jwks(monkeypatch)
    assert auth.enderecos_jwks() == ["http://gateway:8080/.well-known/jwks.json",
                                     "https://identity.matheus-alves.dev/.well-known/jwks.json"]


def test_jwks_injetado_pela_infra_vem_primeiro(monkeypatch):
    # Na AWS, desde 07/12: JWT_JWKS_URL e JWKS_URL apontam para o usuarios-service de lá.
    sem_variaveis_de_jwks(monkeypatch)
    aws = "http://usuarios-service:8101/.well-known/jwks.json"
    monkeypatch.setenv("JWT_JWKS_URL", aws)
    monkeypatch.setenv("JWKS_URL", aws)
    assert auth.enderecos_jwks() == [aws, "http://gateway:8080/.well-known/jwks.json",
                                     "https://identity.matheus-alves.dev/.well-known/jwks.json"]


def test_auth_jwks_url_manda_sozinha(monkeypatch):
    sem_variaveis_de_jwks(monkeypatch)
    monkeypatch.setenv("JWT_JWKS_URL", "http://usuarios-service:8101/.well-known/jwks.json")
    monkeypatch.setenv("AUTH_JWKS_URL", "http://usuarios-falso:8101/.well-known/jwks.json")
    assert auth.enderecos_jwks() == ["http://usuarios-falso:8101/.well-known/jwks.json"]


def test_primeiro_jwks_fora_do_ar_usa_o_segundo(monkeypatch):
    # Como na AWS: o gateway responde 502 no JWKS, e o Identity-Service está no servidor dele.
    jwks_por_endereco(monkeypatch, gateway=JwksForaDoAr(), identity=JwksFalso())
    assert auth.decodificar(token_da_autenticacao()).perfil == "comprador"


def test_primeiro_jwks_sem_o_kid_usa_o_segundo(monkeypatch):
    jwks_por_endereco(monkeypatch, gateway=JwksSemOKid(), identity=JwksFalso())
    assert auth.decodificar(token_da_autenticacao()).perfil == "comprador"


def test_nenhum_jwks_conhece_o_kid_e_401(monkeypatch):
    jwks_por_endereco(monkeypatch, gateway=JwksForaDoAr(), identity=JwksSemOKid())
    assert codigo(token_da_autenticacao()) == (401, "TOKEN_INVALIDO")


def test_todos_os_jwks_fora_do_ar_e_503(monkeypatch):
    jwks_por_endereco(monkeypatch, gateway=JwksForaDoAr(), identity=JwksForaDoAr())
    assert codigo(token_da_autenticacao()) == (503, "AUTENTICACAO_INDISPONIVEL")


def test_formato_do_kit_com_hs256(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    token = jwt.encode({"sub": "usr-1", "empresaId": "emp-1", "perfil": "fornecedor",
                        "exp": int(time.time()) + 60}, SEGREDO, algorithm="HS256")
    assert auth.decodificar(token) == auth.Usuario(id="usr-1", empresa_id="emp-1", perfil="fornecedor")


def test_token_da_autenticacao_vale_mesmo_com_hs256_configurado(monkeypatch):
    # Na AWS a Infra injeta JWT_ALGORITHM=HS256 por padrão; o token RS256 do Identity-Service
    # continua valendo, conferido pelo JWKS, com emissor e audiência (L18).
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    assert auth.decodificar(token_da_autenticacao(active_scope="CARRIER")) == auth.Usuario(
        id="usr-7", empresa_id="emp-34", perfil="transportadora")
    assert codigo(token_da_autenticacao(aud="outro-sistema")) == (401, "TOKEN_INVALIDO")
    assert codigo(token_da_autenticacao(chave=OUTRA_CHAVE)) == (401, "TOKEN_INVALIDO")


def test_hs256_so_vale_com_hs256_configurado():
    token_do_kit = jwt.encode({"sub": "usr-1", "empresaId": "emp-1", "perfil": "admin",
                               "exp": int(time.time()) + 60}, SEGREDO, algorithm="HS256")
    assert codigo(token_do_kit) == (401, "TOKEN_INVALIDO")  # configurado RS256 (padrão)


@pytest.mark.parametrize("configurado", ["RS256", "HS256"])
def test_chave_publica_nao_serve_de_segredo(monkeypatch, configurado):
    # Ataque de confusão de algoritmo: assinar em HS256 usando a chave PÚBLICA (que é pública)
    # como segredo. O HS256 só é conferido com JWT_SECRET_KEY, nunca com a chave do JWKS.
    # O PyJWT se recusa a assinar com uma chave PEM em HS256, então o token é montado à mão.
    monkeypatch.setenv("JWT_ALGORITHM", configurado)
    publica = CHAVE.public_key().public_bytes(serialization.Encoding.PEM,
                                              serialization.PublicFormat.SubjectPublicKeyInfo)

    def b64(dados: bytes) -> str:
        return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()

    cabecalho = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": KID}).encode())
    corpo = b64(json.dumps({"sub": "x", "empresaId": "e", "perfil": "admin", "tenant_id": "e",
                            "active_scope": "BUYER", "platform_role": "PLATFORM_ADMIN",
                            "iss": "identity-service", "aud": "b2b-platform", "exp": 9999999999}).encode())
    assinatura = b64(hmac.new(publica, f"{cabecalho}.{corpo}".encode(), hashlib.sha256).digest())
    assert codigo(f"{cabecalho}.{corpo}.{assinatura}") == (401, "TOKEN_INVALIDO")


def test_algoritmo_none_e_recusado(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    sem_assinatura = jwt.encode({"sub": "x", "empresaId": "e", "perfil": "admin", "exp": int(time.time()) + 60},
                                None, algorithm="none")
    assert codigo(sem_assinatura) == (401, "TOKEN_INVALIDO")


def test_algoritmo_desconhecido_na_configuracao(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "none")
    with pytest.raises(RuntimeError):
        auth.decodificar(token_da_autenticacao())
