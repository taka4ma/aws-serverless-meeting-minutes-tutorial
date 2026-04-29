# AWS Lambda + Amazon Transcribe + Amazon Bedrock 学習 STEP 4: コードの確認とLambda関数のデプロイ

## 概要

このステップでは、`src/lambda_function.py` のコードを確認し、Lambda関数のデプロイとS3トリガーの設定を行います。

このステップでは、STEP 3で使用したシェル変数を引き続き使います。シェルセッションが変わった場合に備えて、まずは冒頭で再定義しておきましょう。

```bash
export PREFIX="yourname-meeting"   # STEP 3 で設定した値
export AWS_DEFAULT_REGION=ap-northeast-1
export ROLE_NAME="meeting-minutes-lambda-role"
echo "バケット名プレフィックス: ${PREFIX}"
echo "AWSリージョン: ${AWS_DEFAULT_REGION}"
echo "IAMロール名: ${ROLE_NAME}"
```

Lambda関数の作成では、STEP 3で作成したIAMロールのARNも使用します。ロール名から再取得して、値を確認しておきます。

```bash
ROLE_ARN=$(aws iam get-role --role-name "${ROLE_NAME}" --query 'Role.Arn' --output text)
echo "${ROLE_ARN}"
```

## コードの確認

`src/lambda_function.py` は、グローバル設定と3つの主要な関数で構成されています。

```
lambda_function.py
├── グローバル設定（クライアント・定数）
├── transcribe_audio()  … 音声ファイルを文字起こしする
├── generate_minutes()  … 文字起こし結果から議事録を生成する
└── lambda_handler()    … S3 イベントを受け取るエントリポイント
```

### グローバル設定

```python
s3_client = boto3.client('s3')
transcribe_client = boto3.client('transcribe')
bedrock_client = boto3.client(
    'bedrock-runtime',
    region_name=os.environ.get('AWS_REGION', 'ap-northeast-1')
)

MODEL_ID = 'global.anthropic.claude-haiku-4-5-20251001-v1:0'
```

AWSクライアントはグローバルスコープで初期化します。Lambdaのコンテナーが再利用される際に
接続が使い回されるため、関数内で毎回初期化するよりも効率的です。Bedrockクライアントでは、Lambda実行環境で自動設定される`AWS_REGION`を参照することで、関数が実行されているリージョンに合わせて接続先を決めています。

`MODEL_ID`には、Claude Haiku 4.5の基盤モデルIDではなく、グローバル推論プロファイルIDを設定しています。`ap-northeast-1`（東京）ではこのモデルのIn-Region呼び出しがサポートされていないため、このIDを使ってAmazon Bedrock側に最適な推論先リージョンへのルーティングを任せます。

### `transcribe_audio()` — 音声文字起こし

音声ファイルのS3 URIを受け取り、文字起こし結果のテキストを返します。

処理フローは以下のとおりです。

1. `start_transcription_job()` でジョブを開始する
2. `get_transcription_job()` を5秒ごとに呼び出して完了を待機する（ポーリング）
3. 完了後、結果JSONをダウンロードしてテキストを抽出する

### `generate_minutes()` — 議事録生成

文字起こしテキストを受け取り、Amazon Bedrock（Claude Haiku 4.5）に渡して
Markdown形式の議事録を返します。

```python
def generate_minutes(transcript_text):
    prompt = f"""以下は会議の文字起こし内容です。この内容をもとに、Markdown形式で議事録を作成してください。
    ...
    {transcript_text}
    """
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}]
    })
    response = bedrock_client.invoke_model(modelId=MODEL_ID, body=body)
    result = json.loads(response['body'].read())
    return result['content'][0]['text']
```

ここでは`bedrock-runtime`クライアントの`invoke_model()`を使用しています。
このとき、`modelId`にはグローバル推論プロファイルIDを指定し、リクエストボディにはAnthropic系モデルが受け付けるMessages形式（`anthropic_version` / `messages`）を渡しています。

### `lambda_handler()` — エントリポイント

S3イベントを受け取り、以下の順序で処理します。

```
S3 イベント受信
  → 音声ファイルの拡張子チェック（非対応形式はスキップ）
  → transcribe_audio() で文字起こし
  → generate_minutes() で議事録生成
  → 議事録を {PREFIX}-minutes バケットに .md ファイルとして保存
```

入力バケット名が `yourname-meeting-audio` の場合、出力先は `-audio` を `-minutes` に置き換えた
`yourname-meeting-minutes` バケットになります。

## デプロイパッケージの作成

AWS LambdaのPythonランタイムには`boto3`が含まれていますが、ランタイム側のSDKは自動更新されます。このチュートリアルでは、他の依存ライブラリとのバージョン不整合を避けて再現性を高めるため、`boto3`もデプロイパッケージに含めます。動作確認時に使用した版は`1.42.97`なので、以降の手順でもこの版に固定します。

まず、依存ライブラリを配置する作業用ディレクトリへ、動作確認済みの`boto3==1.42.97`をインストールします。

```bash
python3 -m pip install --target ./package boto3==1.42.97
ls package | head
```

次に、Lambda関数本体を同じディレクトリへコピーしてから、ZIPファイルに圧縮します。AWS Lambdaではハンドラーを`ファイル名.関数名`（例: `lambda_function.lambda_handler`）の形式で指定するため、`lambda_function.py`はZIPアーカイブのルートに配置する必要があります。

```bash
cp src/lambda_function.py package/
cd package
zip -r ../function.zip .
cd ..
```

### ZIPファイルの内容確認

パッケージが正しく作成されたかを確認します。

```bash
unzip -l function.zip
```

`lambda_function.py`に加えて、`boto3`・`botocore`・`s3transfer`などのディレクトリやファイルがZIPに含まれていれば問題ありません。

## Lambda関数のデプロイ

このLambda関数はAmazon Transcribeの文字起こしジョブが完了するまで、Lambdaの実行中にポーリング（繰り返し確認）します。そのため、Lambdaの最大実行時間である900秒（15分）を超える処理は継続できません。デフォルトの3秒では短すぎるため、このチュートリアルではタイムアウトを900秒に設定します。

Lambda関数名は、このステップで初めて登場する識別子です。このあと作成・更新・確認で繰り返し使うため、先にシェル変数として定義しておきます。

```bash
export FUNCTION_NAME="meeting-minutes"
echo "Lambda関数名: ${FUNCTION_NAME}"
```

IAMロールはSTEP 3で作成した直後、AWS内部で反映が完了するまで少し時間がかかることがあります。`create-function`をすぐ実行すると、まれに`The role defined for the function cannot be assumed by Lambda`で失敗するため、まずロールの存在確認を行い、失敗時の再実行に備えます。

```bash
aws iam wait role-exists --role-name "${ROLE_NAME}"
echo "IAMロールの存在を確認しました"
```

```bash
aws lambda create-function \
  --function-name "${FUNCTION_NAME}" \
  --runtime python3.12 \
  --role "${ROLE_ARN}" \
  --handler lambda_function.lambda_handler \
  --zip-file fileb://function.zip \
  --timeout 900 \
  --memory-size 256
```

**補足:** もし`The role defined for the function cannot be assumed by Lambda`が表示された場合は、IAMロールの伝播待ちです。30秒ほど待ってから、同じ`aws lambda create-function`コマンドを再実行してください。

作成を確認します。

```bash
aws lambda get-function --function-name "${FUNCTION_NAME}" --query 'Configuration.[FunctionName,Timeout,MemorySize,State]'
# 出力例: ["meeting-minutes", 900, 256, "Active"]
```

### コードを変更した場合の再デプロイ

`src/lambda_function.py` を修正した場合は、作業用ディレクトリ内のファイルを更新してから、zipを作り直して `update-function-code` を実行します。

```bash
# Lambda関数コードを作業用ディレクトリへ反映
cp src/lambda_function.py package/lambda_function.py

# zip の更新
cd package
zip -r ../function.zip .
cd ..

# コードの更新
aws lambda update-function-code \
  --function-name "${FUNCTION_NAME}" \
  --zip-file fileb://function.zip
```

更新の完了を確認します。

```bash
aws lambda get-function \
  --function-name "${FUNCTION_NAME}" \
  --query 'Configuration.[LastModified,State,LastUpdateStatus]'
# 出力例: ["2026-04-12T10:00:00.000+0000", "Active", "Successful"]
```

**補足:** `boto3`のバージョンを変更したい場合や、別の依存ライブラリを追加した場合は、デプロイパッケージの作成手順に戻って`python3 -m pip install --upgrade --target ./package ...`を再実行してからZIPを作り直してください。

## S3トリガーの設定

音声ファイルが`{PREFIX}-audio`バケットにアップロードされたとき、自動的にLambda関数が起動するように設定します。S3がLambdaを直接呼び出せるよう、Lambda側の許可設定とS3側の通知設定の2つが必要です。

### Lambdaへのリソースポリシーの追加

S3はLambdaとは別のAWSサービスです。S3がLambda関数を呼び出すには、Lambda側でS3からの呼び出しを許可するリソースポリシーを追加する必要があります。

```bash
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
echo "${ACCOUNT_ID}"

STATEMENT_ID="s3-trigger-$(date +%Y%m%d%H%M%S)"
echo "${STATEMENT_ID}"

aws lambda add-permission \
  --function-name "${FUNCTION_NAME}" \
  --statement-id "${STATEMENT_ID}" \
  --action "lambda:InvokeFunction" \
  --principal "s3.amazonaws.com" \
  --source-arn "arn:aws:s3:::${PREFIX}-audio" \
  --source-account "${ACCOUNT_ID}"
```

手順を再実行しやすいように、`statement-id` にはタイムスタンプ付きの値を使います。

### S3バケット通知の設定

次に、S3バケット側でオブジェクト作成イベントをLambdaに通知するよう設定します。この設定により、バケットへのファイルアップロードが自動的にLambda関数の呼び出しにつながります。

```bash
FUNCTION_ARN=$(aws lambda get-function \
  --function-name "${FUNCTION_NAME}" \
  --query 'Configuration.FunctionArn' \
  --output text)
echo "${FUNCTION_ARN}"

aws s3api put-bucket-notification-configuration \
  --bucket "${PREFIX}-audio" \
  --notification-configuration "{
    \"LambdaFunctionConfigurations\": [
      {
        \"LambdaFunctionArn\": \"${FUNCTION_ARN}\",
        \"Events\": [\"s3:ObjectCreated:*\"]
      }
    ]
  }"
```

設定を確認します。

```bash
aws s3api get-bucket-notification-configuration --bucket "${PREFIX}-audio"
```

## 次のステップへ

Lambda関数のデプロイとS3トリガーの設定が完了しました。次のステップ「[STEP 5: テストと検証](./tutorial-step5.md)」に進んでください。実際に音声ファイルをアップロードして、パイプライン全体の動作を確認します。
