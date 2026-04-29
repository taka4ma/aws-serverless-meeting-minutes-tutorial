# AWS Lambda + Amazon Transcribe + Amazon Bedrock 学習 STEP 2: Amazon Bedrockの有効化

## 概要

このステップでは、個人AWSアカウントでAmazon Bedrockを有効化し、議事録生成に使用する**Claude Haiku 4.5**へのアクセスを申請します。

Amazon Bedrockは、複数のAI企業が提供する基盤モデルをAWS上から統一的に利用できるサービスです。本チュートリアルでは、AWS Transcribeによる音声文字起こし結果をClaude Haiku 4.5に渡し、議事録形式に整形します。

**補足:** 2026年4月29日時点では、`ap-northeast-1`（東京）からClaude Haiku 4.5を呼び出す場合、基盤モデルIDを直接指定するのではなく、グローバル推論プロファイルIDの`global.anthropic.claude-haiku-4-5-20251001-v1:0`を使う構成が必要です。このチュートリアルでも、以降のステップはこの前提で進めます。

## Amazon Bedrockコンソールを開く

1. [AWSマネジメントコンソール](https://console.aws.amazon.com/)にサインインする
2. 右上のリージョン選択で**「アジアパシフィック（東京）ap-northeast-1」**を選択する
3. 検索バーに**「Bedrock」**と入力し、**Amazon Bedrock**を選択してコンソールを開く

## モデルアクセスを確認する

以下の手順でAnthropicモデルへのアクセスを確認・準備します。

1. 左サイドバーの**「モデルカタログ」**を選択する
2. 検索バーに**「Claude Haiku 4.5」**と入力する
3. **Claude Haiku 4.5**を選択する
4. **「プレイグラウンドで開く」**をクリックしてPlaygroundを開く
5. 初回利用の場合、利用用途の入力フォームが表示されることがある
   - 表示された場合は内容を入力し、利用規約に同意して送信する
   - 表示されない場合は、そのままモデルにアクセスできる

**利用用途フォームの入力例**
| 項目 | 入力例 |
|------|--------|
| **Company name** | 氏名（例：`Taro Yamada`）または`Individual` |
| **Company website URL** | GitHubプロフィールURL（例：`https://github.com/your-username`） |
| **What industry do you operate in?** | `Other`, `Software Development` |
| **Who are the intended users you are building for?** | `Internal users (employees, staff, team members)` |
| **Describe your use cases** | `I am building a serverless meeting minutes generation system using Amazon Transcribe and Amazon Bedrock. The system transcribes audio recordings of meetings and generates structured meeting minutes using a large language model. This is for personal learning and internal use only.` |

フォーム送信後、申請が承認されると（通常は数分〜数時間）モデルへのアクセスが有効になります。

## Playgroundで応答を確認する

モデルカタログに対象モデルが表示されていても、実際に推論リクエストを送るまでは利用可能な状態か判断しづらいことがあります。STEP 5でLambda経由の動作確認に進む前に、Bedrock Playgroundで短いプロンプトを1回実行し、Claude Haiku 4.5が実際に応答を返せることをここで確認しておくと、後続の切り分けがしやすくなります。

1. 先ほど開いたPlayground画面で、チャットモードになっていることを確認する
2. 入力欄に次のプロンプトを貼り付ける

```text
Describe the purpose of a 'hello world' program in one line.
```

3. 実行ボタンを押して応答を待つ
4. Claude Haiku 4.5から1行の説明文が返ってくることを確認する

エラーが表示される場合は、モデルアクセスの有効化がまだ反映中である可能性があります。数分待って再試行し、それでも応答が返らない場合は、モデルカタログ画面に戻ってClaude Haiku 4.5の利用状態を再確認してください。

**モデルをClaude Haiku 4.5に選定した理由**

議事録生成は一般的なテキスト処理タスクであり、Haikuは低コスト・低遅延のモデルです。大規模な推論能力を必要とせず、コストを抑えながら十分な品質で議事録を生成できます。

## アクセス許可を確認する

AWS CLIを使うと、東京リージョンでClaude Haiku 4.5がカタログ上で利用可能になっているかを追加で確認できます。ここで実行する`list-foundation-models`はモデル一覧の確認用コマンドであり、実際に応答を返せること自体は直前のPlayground手順で確認します。

**補足:** `list-foundation-models`はリージョンで提供されているすべての基盤モデルのカタログを返します。`modelLifecycle.status`が`ACTIVE`のものが現役で使用可能なモデルです。

```bash
export AWS_DEFAULT_REGION=ap-northeast-1
echo "${AWS_DEFAULT_REGION}"

aws bedrock list-foundation-models \
  --region "${AWS_DEFAULT_REGION}" \
  --query "modelSummaries[?contains(modelId, 'claude-haiku') && modelLifecycle.status=='ACTIVE']"
```

出力に`claude-haiku-4-5-20251001`が含まれていれば、東京リージョンのモデルカタログ上でClaude Haiku 4.5を利用できる状態です。

```json
[
    {
        "modelArn": "arn:aws:bedrock:ap-northeast-1::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0",
        "modelId": "anthropic.claude-haiku-4-5-20251001-v1:0",
        ...
        "modelLifecycle": {
            "status": "ACTIVE"
        }
    }
]
```

この確認コマンドでは基盤モデルのカタログを見ていますが、STEP 4でLambda関数から実際に呼び出すときは、次のグローバル推論プロファイルIDを使います。

```text
global.anthropic.claude-haiku-4-5-20251001-v1:0
```

## 次のステップ

Amazon Bedrockの有効化が完了したら、「[STEP 3: インフラ構築](./tutorial-step3.md)」に進んでください。次のステップでは、S3バケット・IAMロール（Bedrock呼び出し権限を含む）の作成を行います。
