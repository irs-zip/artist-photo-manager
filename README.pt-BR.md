# Artist Photo Manager — Português do Brasil

O Artist Photo Manager é uma aplicação web auto-hospedada que encontra fotos de artistas no
Last.fm, permite revisar correspondências duvidosas e cria apenas os arquivos `artist.jpg`
ausentes. Foi pensado para bibliotecas usadas pelo Navidrome, mas não depende dele.

Depois que o servidor inicia, a configuração é realizada inteiramente pela interface web. O
aplicativo oferece inglês e português do Brasil.

## Funcionalidades

- Localiza pastas sem `artist.jpg` e adiciona correspondências exatas do Last.fm automaticamente.
- Mostra a foto de cada candidato duvidoso antes da aprovação.
- Aceita outro link de artista do Last.fm quando os resultados não estão corretos.
- Permite anexar um JPG/JPEG do computador do administrador quando o Last.fm não possui uma foto
  adequada.
- Oferece um navegador protegido de diretórios do servidor e um diagnóstico real de permissões.
- Mantém análise, revisão e gravação no sistema de arquivos como etapas separadas.

## Garantias de segurança

- Nunca sobrescreve um `artist.jpg` existente.
- Analisa as pastas de artistas um nível abaixo da raiz configurada.
- Ignora pastas de artistas que sejam links simbólicos.
- Valida tamanho, tipo e dimensões das imagens.
- Exige que anexos manuais sejam JPEG, tenham no máximo 20 MiB e pelo menos 300 × 300 pixels.
- Cria os arquivos de forma exclusiva.
- Testa leitura e gravação reais e remove os arquivos temporários.
- Mantém anexos em uma área privada, vinculados a uma análise e artista, removendo-os após o uso ou
  vencimento.

## Início rápido com Docker Compose

1. Copie `.env.example` para `.env`.
2. Configure `MUSIC_PATH`, `APM_UID` e `APM_GID` conforme o host (`id -u` e `id -g`).
3. Crie `config` e permita a gravação pelo UID/GID escolhido.
4. Execute `docker compose up -d`.
5. Consulte o token inicial com `docker compose logs artist-photo-manager`.
6. Abra `http://localhost:8000/setup` e conclua a configuração.

O diretório indicado em `MUSIC_PATH` será montado como `/music`. Informe `/music` na interface.
O diagnóstico usa as permissões efetivas do processo e não altera proprietário, grupos ou ACLs
do host.

Exemplo de preparação no Linux:

```bash
cp .env.example .env
mkdir -p config
sudo chown "$(id -u):$(id -g)" config
docker compose up -d
```

## Last.fm

A chave da API é opcional. O assistente e a tela de configurações oferecem o link para a
[criação da credencial](https://www.last.fm/api/account/create) e validam a chave informada.
Com uma chave, a busca usa a API documentada `artist.search`. Sem ela, fica disponível o modo de
busca pública legado. A imagem é validada a partir dos metadados públicos da página do artista.

Se nenhum candidato do Last.fm estiver correto, abra **Revisar** e selecione um JPEG no computador
que está usando o navegador. O aplicativo valida e mostra a prévia antes de adicionar a imagem à
fila. Ela só será gravada na biblioteca quando o administrador iniciar a etapa final de download.

Chaves, senhas, banco e configurações locais ficam em `/config` e não devem ser enviados ao Git.
Cada usuário é responsável por observar os termos do Last.fm e os direitos aplicáveis às imagens.

Consulte também a [instalação em Debian e LXC](docs/debian-lxc.md) e a
[configuração inicial](docs/configuration.md). O processo de publicação está descrito no
[checklist de release](docs/releasing.md).
