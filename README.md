# yosemi-rsvp

毎週日曜日22:00（日本時間）の定例イベントについて、対象Roleのメンバーから出欠を集める `discord.py` Botです。イベント日時はDiscordのUnix時刻表記で投稿するため、各ユーザーのタイムゾーンに合わせて表示されます。SQLiteをBotと同じサーバーに保存し、有料サービスや外部DBは使用しません。

## セットアップ

### 1. Pythonをインストール

Python 3.11以上をインストールしてください。Windowsではインストール時に「Add Python to PATH」を有効にします。

### 2. 仮想環境を作成

プロジェクトディレクトリで実行します。

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3. 依存ライブラリをインストール

```powershell
python -m pip install -r requirements.txt
```

`tzdata`もインストールされます。WindowsなどOS側にIANAタイムゾーンデータがない環境でも、Botが `Asia/Tokyo` を確実に利用するために必要です。

### 4〜8. Discord Developer Portalの設定

1. [Discord Developer Portal](https://discord.com/developers/applications)で「New Application」を選び、Applicationを作成します。
2. 「Bot」ページでBotを作成し、Tokenを取得します。Tokenは他人に公開しないでください。
3. 「Bot」ページの **Privileged Gateway Intents** で **SERVER MEMBERS INTENT** をONにします。コード側でも `intents.members = True` を設定しています。
4. 「OAuth2 > URL Generator」で `bot` と `applications.commands` を選び、Bot権限を付けてサーバーへ招待します。

### 9. 必要なBot権限

対象チャンネルに次の権限だけを付与してください。Administratorは不要です。

- View Channels
- Send Messages
- Embed Links
- Read Message History
- Use Application Commands

募集メッセージでは対象Roleをメンションします。対象Roleの設定で「このRoleを誰でもメンション可能」をONにすれば、BotにMention Everyone権限を与えなくても利用できます。Roleをメンション可能にできない場合だけ、対象チャンネルでBotにMention Everyone権限を追加してください。未回答者へのUser Mentionも通常のメンションです。

### 10〜12. IDを取得

Discordの「ユーザー設定 > 詳細設定 > 開発者モード」をONにします。その後、サーバー名を右クリックしてGuild ID、対象チャンネルを右クリックしてChannel ID、対象Roleを右クリックしてRole IDをコピーします。Botには対象Guildへの参加と、対象Roleのメンバーを参照できる設定が必要です。

### 13. config.yamlを作成

```powershell
Copy-Item config.example.yaml config.yaml
```

`config.yaml`を編集します。

```yaml
guild_id: 123456789012345678
channel_id: 123456789012345678
target_role_id: 123456789012345678
send_start_notification: true
```

`send_start_notification` を `false` にすると、日曜日22:00の開始通知を停止できます。

Discord上の日時は `<t:UNIX時刻:F>` 形式で表示されます。例えば日本時間の日曜日22:00は、閲覧者のDiscord設定に応じた日時として表示されます。

### 14. .envを作成

```powershell
Copy-Item .env.example .env
```

`.env`にBot Tokenを設定します。

```text
DISCORD_TOKEN=ここにBot Token
```

Tokenを `config.yaml` やソースコードに書かないでください。

### 15. Botを起動

```powershell
python bot.py
```

初回起動時に `data/attendance.db` と `data` ディレクトリが自動作成されます。SQLiteのForeign Keyも有効化されます。

### 16. Slash Commandを確認

Guild単位で同期するため、起動後に対象Guildで `/attendance_help` などが表示されます。管理系コマンドはAdministratorまたはManage Guild権限が必要です。通常ユーザーは出欠ボタンだけ利用します。

### 17. テスト用にスケジュールを一時変更

本番の時刻は `utils.py` の `event_deadlines` と `scheduler.py` で、タイムゾーンは `Asia/Tokyo` で固定しています。スケジュールは、水曜日20:00に対象Roleをメンションして募集、土曜日20:00に催促、土曜日22:00に参加者発表、日曜日22:00に開始通知です。テスト時は、実際の時刻計算を壊さないよう、テスト用ブランチで `event_deadlines` の時刻を一時変更してBotを再起動してください。テスト後は必ず本番値へ戻してください。手動テストには `/attendance_create`、`/attendance_remind`、`/attendance_announce` も利用できます。

### 18. SQLiteの保存場所

データベースは `data/attendance.db` です。`events.event_date` と `attendance(event_id, user_id)` にUNIQUE制約があり、再起動・再実行時の重複投稿を送信済みフラグで抑止します。過去の出欠ボタンはPersistent Viewとして再起動後も動作します。

### 19. バックアップ

Botを停止してから、DBファイルを別の安全な場所へコピーしてください。

```powershell
Copy-Item data\attendance.db backups\attendance-$(Get-Date -Format yyyyMMdd-HHmmss).db
```

`backups` ディレクトリは必要に応じて作成してください。`.env`も安全に別管理し、Gitや公開場所へ置かないでください。

## テスト

```powershell
pytest -q
python -m compileall .
```

日付計算、JSTの締切、回答の新規登録・変更・重複防止、未回答者判定の基本テストを含みます。

## 構成

- `bot.py`: Bot起動、Intent、Persistent View登録、Slash Command同期
- `config.py`: `.env` と `config.yaml` の読み込み・検証
- `database.py`: SQLite初期化、イベント、出欠、冪等フラグ
- `attendance.py`: Button UI、出欠処理、管理者Slash Command、表示内容
- `scheduler.py`: JSTの毎分スケジューラーと再起動後の追いつき処理
- `utils.py`: 日曜日計算、JST締切、Discord Unix時刻表示
- `tests/`: unit test

## 現時点の注意点

- Discord APIの送信とDB更新は別システムなので、送信直後にプロセスが強制終了した場合、極めて小さいタイミングで再送の可能性があります。通常の再起動ではDBフラグにより重複を抑止します。
- Bot起動時にGuildが取得できない、RoleやChannelがない、権限不足などの場合はログにエラーを出します。設定とDeveloper PortalのIntent・権限を確認してください。
- 非常に人数が多い場合、参加者発表はDiscordの2,000文字上限を超えないよう末尾を省略します。
