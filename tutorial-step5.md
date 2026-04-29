# AWS Lambda + Amazon Transcribe + Amazon Bedrock 学習 STEP 5: テストと検証

## 概要

このステップでは、パイプライン全体の動作を2段階で確認します。まずダミーイベントでLambda関数を直接起動して検証し、次にS3トリガーを使ったエンドツーエンドの動作を確認します。

```
音声ファイルをアップロード
  → Lambdaが起動（S3トリガー）
  → Transcribe で文字起こし
  → Bedrock（Claude Haiku 4.5のグローバル推論プロファイル）で議事録生成
  → {PREFIX}-minutes バケットに .md ファイルが保存される
```

## 事前準備

このステップでは、STEP 4までで使ってきたシェル変数を引き続き使います。シェルセッションが変わった場合に備えて、最初に再定義しておきましょう。

```bash
export PREFIX="yourname-meeting"   # STEP 3で設定した値
export AWS_DEFAULT_REGION=ap-northeast-1
export ROLE_NAME="meeting-minutes-lambda-role"
export POLICY_NAME="meeting-minutes-lambda-policy"
export FUNCTION_NAME="meeting-minutes"
echo "バケット名プレフィックス: ${PREFIX}"
echo "AWSリージョン: ${AWS_DEFAULT_REGION}"
echo "IAMロール名: ${ROLE_NAME}"
echo "IAMアクセス許可ポリシー名: ${POLICY_NAME}"
echo "Lambda関数名: ${FUNCTION_NAME}"
```

## ダミーイベントを使ったテスト

### ダミーイベントとは

ダミーイベントとは、S3へのファイルアップロード通知を模倣したJSON形式のデータです。Lambda関数を直接起動できるため、S3に同じファイルを再度アップロードせずに何度でも実行できます。

### 音声ファイル名と出力ファイル名を決める

ダミーイベントの作成や出力ファイルの確認では、同じ音声ファイル名を使います。後続のコマンドで参照できるよう、先に変数を定義しておきます。初回実行時もこの設定は必要です。

```bash
AUDIO_NAME="test-meeting.mp3"   # 例。実際はSTEP 3でS3バケットへアップロードした音声ファイル名を指定します
OUTPUT_FILE="${AUDIO_NAME%.*}.md"
echo "${AUDIO_NAME}"
echo "${OUTPUT_FILE}"
```

### 出力ファイルを削除する

前回のテストで`${PREFIX}-minutes`バケットに出力ファイルが残っている場合は削除します。初回実行時は、この削除コマンドだけスキップしてください。

```bash
aws s3 rm "s3://${PREFIX}-minutes/${OUTPUT_FILE}"
```

### ダミーイベントファイルの作成

`aws-config/dummyS3Event-template.json`をコピーし、環境に合わせて編集します。

```bash
# テンプレートをコピー
cp aws-config/dummyS3Event-template.json aws-config/dummyS3Event.json

# リージョンを置換
sed -i "" "s/AWS_REGION/${AWS_DEFAULT_REGION}/g" aws-config/dummyS3Event.json

# S3バケット名・ARNを置換
AUDIO_BUCKET="${PREFIX}-audio"
echo "${AUDIO_BUCKET}"
sed -i "" "s/SOURCE_BUCKET_NAME/${AUDIO_BUCKET}/g" aws-config/dummyS3Event.json
sed -i "" "s|SOURCE_BUCKET_ARN|arn:aws:s3:::${AUDIO_BUCKET}|g" aws-config/dummyS3Event.json

# 音声ファイル名を指定
sed -i "" "s/\"key\": \"OBJECT_KEY\"/\"key\": \"${AUDIO_NAME}\"/g" aws-config/dummyS3Event.json

# テンプレートとの差分を確認
diff -u aws-config/dummyS3Event-template.json aws-config/dummyS3Event.json
```

**補足:** `${AWS_DEFAULT_REGION}`・`${PREFIX}`・`${ROLE_NAME}`・`${FUNCTION_NAME}`は、このドキュメント冒頭で再定義した値を使います。

### Lambda関数をダミーイベントで実行する

```bash
aws lambda invoke \
  --function-name "${FUNCTION_NAME}" \
  --payload file://aws-config/dummyS3Event.json \
  --cli-binary-format raw-in-base64-out \
  response.json
```

正常終了時は`response.json`に`null`が返ります。

### テスト結果の確認（CloudWatch Logs）

Lambda関数の実行状況やエラーはCloudWatch Logsで確認できます。以下の手順で最新のログを取得し、実行結果を確認します。

1. 最新のログストリーム名を取得  
   ログストリームとは、Lambda関数の実行環境ごとにCloudWatch Logs上で作成されるログのまとまり（単位）です。同じ実行環境が再利用される間は、複数回の実行ログが同じログストリームに追記されることがあります。

   ```bash
   LOG_GROUP="/aws/lambda/${FUNCTION_NAME}"
   echo "${LOG_GROUP}"

   LOG_STREAM=$(aws logs describe-log-streams \
     --log-group-name "${LOG_GROUP}" \
     --order-by LastEventTime \
     --descending \
     --max-items 1 \
     --query 'logStreams[0].logStreamName' \
     --output text)
   echo "${LOG_STREAM}"
   ```

2. ログ内容を確認  
   取得したログストリーム名を使って、実際のLambda関数の実行ログを確認します。

   ```bash
   aws logs get-log-events \
     --log-group-name "${LOG_GROUP}" \
     --log-stream-name "${LOG_STREAM}" \
     --query 'events[*].message' \
     --output text
   ```

ログを確認する際のポイント：

- `Lambda関数開始! S3イベントの処理中...` で関数が正常に開始されているか
- `処理対象ファイル: s3://...` で正しいファイル名・バケット名が出ているか
- `文字起こしジョブ ... の最終ステータス: COMPLETED` でTranscribeジョブが正常終了しているか
- `議事録をアップロードしました: s3://...` で出力バケットへのアップロードが成功しているか
- エラー時は関連するエラーメッセージが出力されるので、内容を確認し権限や設定を見直してください

以下は、音声ファイル名が`test-meeting.mp3`の場合のログ出力例です。

```
Lambda関数開始! S3イベントの処理中...
処理対象ファイル: s3://yourname-meeting-audio/test-meeting.mp3
文字起こし処理を開始します。JobName: transcription-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
文字起こしジョブを開始します: transcription-..., File: s3://yourname-meeting-audio/test-meeting.mp3
文字起こしジョブ開始リクエスト成功: transcription-...
文字起こしジョブ transcription-... のステータス: IN_PROGRESS (待機中...)
...（数十秒〜数分後）...
文字起こしジョブ transcription-... の最終ステータス: COMPLETED
文字起こし結果URIを取得しました: https://...
文字起こし結果の取得成功: transcription-...
議事録生成処理を開始します。
Bedrock で議事録を生成します。モデル: global.anthropic.claude-haiku-4-5-20251001-v1:0
議事録の生成が完了しました。
一時ファイルに書き込み完了: /tmp/xxxxxxxx.md
議事録をアップロードしました: s3://yourname-meeting-minutes/test-meeting.md
一時ファイルを削除しました: /tmp/xxxxxxxx.md
Lambda関数終了。処理済み: 1件, エラー: 0件
```

### テスト結果の確認（S3出力バケット）

`{PREFIX}-minutes`バケットに`.md`ファイルが作成されていることを確認します。

```bash
# バケットの内容を確認する
aws s3 ls "s3://${PREFIX}-minutes/"
# 出力例:
# 2026-04-12 10:05:00       2048 test-meeting.md

# 議事録をダウンロードして内容を確認する
aws s3 cp "s3://${PREFIX}-minutes/${OUTPUT_FILE}" "./${OUTPUT_FILE}"
cat "./${OUTPUT_FILE}"
```

ファイルが存在し、内容が議事録になっていれば成功です。

**出力例**

```markdown
# 議事録

## 日時
不明

## 参加者
- 田中
- 山田
- 鈴木

## 議題
- 第3四半期の売上報告
- 新製品ロードマップの確認
- 来期の予算計画

## 決定事項
- 新製品は10月にリリースする
- 予算は前年比110%で申請する

## アクションアイテム
- 田中：売上レポートを来週月曜までに提出する
- 山田：製品仕様書を金曜までにドラフトする

## 議事内容
第3四半期の売上は目標を5%上回り、好調であることが報告された。
新製品については、スケジュールを再確認し、10月リリースで合意した。
...
```

## S3トリガーによる動作確認

実際にS3バケットへファイルをアップロードして、S3トリガー経由でLambda関数が自動起動するエンドツーエンドの動作を確認します。

### 出力ファイルを削除する

ダミーイベントによる実行で作成されたファイルを削除します。

```bash
aws s3 rm "s3://${PREFIX}-minutes/${OUTPUT_FILE}"
```

### 音声ファイルをS3にアップロードする

`${PREFIX}-audio`バケットに音声ファイルをアップロードします。アップロードの瞬間にS3トリガーが発火し、Lambda関数が起動します。

このチュートリアルでは、STEP 4で`s3:ObjectCreated:*`を通知する設定にしています。そのため、同じファイル名の音声ファイルがすでにバケット内にあっても、`aws s3 cp`で再アップロードすれば新しい`PutObject`として扱われ、S3トリガーは再び発火します。音声ファイルを事前に削除する必要はありません。

**補足:** バケット内を見やすくしたい場合や、別のファイルで試したい場合は、アップロード前に音声ファイルを削除するか、別のファイル名を使ってもかまいません。

```bash
AUDIO_FILE="./test-meeting.mp3"   # 例。実際にアップロードする音声ファイル名に置き換えてください
echo "${AUDIO_FILE}"
aws s3 cp $AUDIO_FILE "s3://${PREFIX}-audio/"
```

### テスト結果の確認

S3トリガーによるテストの結果確認は、「ダミーイベントを使ったテスト」の確認手順と同じです。

- 「テスト結果の確認（CloudWatch Logs）」
- 「テスト結果の確認（S3出力バケット）」

の各セクションを参照してください。

## トラブルシューティング

### Lambdaがトリガーされない

- S3バケット通知の設定を確認する（STEP 4）
- LambdaのリソースポリシーにS3からの呼び出し許可があるか確認する

```bash
aws lambda get-policy --function-name "${FUNCTION_NAME}"
```

### `AccessDeniedException`が出る

- IAMロールに必要なポリシーがアタッチされているか確認する

```bash
aws iam list-attached-role-policies --role-name "${ROLE_NAME}"
```

### TranscribeジョブがFAILEDになる

- 音声ファイルの形式が対応しているか確認する（amr、flac、m4a、mp3、mp4、ogg、webm、wav）
- S3バケットのGetObject権限がロールに付与されているか確認する

### Bedrockの呼び出しがエラーになる

- Claude Haiku 4.5へのアクセスが有効化されているか確認する（STEP 2）
- Lambdaコードの`MODEL_ID`が`global.anthropic.claude-haiku-4-5-20251001-v1:0`になっているか確認する
- IAMポリシーで、推論プロファイルARNと基盤モデルARNの両方に`bedrock:InvokeModel`が許可されているか確認する

## 次のステップ

このステップで、音声ファイルをアップロードしてパイプライン全体の動作を確認しました。

S3に音声ファイルをアップロードするだけで、Transcribeによる文字起こしとAmazon Bedrock（Claude Haiku 4.5）による議事録生成が自動的に実行されるサーバーレスパイプラインが構築できています。

不要な課金を防ぐため、学習が終わったら「[STEP 6: クリーンアップ](./tutorial-step6.md)」に進んで、作成したAWSリソースを削除してください。
