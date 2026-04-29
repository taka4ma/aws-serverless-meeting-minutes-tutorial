# AWS Lambda + Amazon Transcribe + Amazon Bedrock 学習 STEP 6: クリーンアップ

## 概要

このステップでは、AWS Lambda + Amazon Transcribe + Amazon Bedrockを使用して構築したサーバーレス議事録自動生成システムのクリーンアップ手順を説明します。AWSリソースは使用後に適切に廃棄することが重要です。とくに、S3バケットやLambda関数などのリソースは、不要なコストが発生する可能性があるため、使用後は必ず削除するようにしましょう。

## 事前準備

このステップでは、STEP 5までで使ってきたシェル変数を引き続き使います。シェルセッションが変わった場合に備えて、まずは再定義しておきましょう。

```bash
export PREFIX="yourname-meeting"   # STEP 3 で設定した値
export AWS_DEFAULT_REGION=ap-northeast-1
export ROLE_NAME="meeting-minutes-lambda-role"
export FUNCTION_NAME="meeting-minutes"
echo "バケット名プレフィックス: ${PREFIX}"
echo "AWSリージョン: ${AWS_DEFAULT_REGION}"
echo "IAMロール名: ${ROLE_NAME}"
echo "Lambda関数名: ${FUNCTION_NAME}"
```

このステップでは、STEP 1と同じ`AWS_DEFAULT_REGION`を再設定してからクリーンアップを進めます。これにより、作成時と同じ東京リージョンのリソースを対象に削除できます。

## S3バケット内のファイルの削除

S3バケットは空でなければ削除できないため、まずバケット内のすべてのオブジェクトを削除します。以下のコマンドで両方のバケットの中身を再帰的に削除します。

```bash
# 音声ファイルバケットからすべてのオブジェクトを再帰的に削除
aws s3 rm "s3://${PREFIX}-audio" --recursive

# 議事録ファイルバケットからすべてのオブジェクトを再帰的に削除
aws s3 rm "s3://${PREFIX}-minutes" --recursive

# バケットが空状態であることを確認
aws s3 ls "s3://${PREFIX}-audio"
aws s3 ls "s3://${PREFIX}-minutes"
```

出力が何も表示されなければバケットは空の状態です。この確認は次のバケット削除ステップに進む前に必須となります。

## S3バケットの削除

S3バケットが空になったら、以下のコマンドでバケット自体を削除します。

```bash
aws s3api delete-bucket --bucket "${PREFIX}-audio"
aws s3api delete-bucket --bucket "${PREFIX}-minutes"
aws s3 ls | grep "${PREFIX}"
```

バケットが削除されていれば、最後のコマンドでは表示されません。

## Transcribeジョブの削除

STEP 5のテストでは、Lambda関数がAmazon Transcribeのジョブを都度作成します。ジョブ名は`transcription-`で始まるため、その一覧を確認してから削除します。

AWS CLIの`--output text`は、ジョブ名が複数あるときにタブ区切りで返すことがあります。シェルによっては、そのタブ区切りの文字列全体が1件のジョブ名として扱われ、削除コマンドでエラーになるため、ここでは改行区切りへ変換して1件ずつ安全に削除します。

```bash
TRANSCRIBE_JOB_NAMES=$(aws transcribe list-transcription-jobs \
  --job-name-contains "transcription-" \
  --query 'TranscriptionJobSummaries[*].TranscriptionJobName' \
  --output text | tr '\t' '\n')
printf '%s\n' "${TRANSCRIBE_JOB_NAMES}"
# 出力例: transcription-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx

if [ "${TRANSCRIBE_JOB_NAMES}" != "None" ] && [ -n "${TRANSCRIBE_JOB_NAMES}" ]; then
  printf '%s\n' "${TRANSCRIBE_JOB_NAMES}" | while IFS= read -r JOB_NAME; do
    [ -n "${JOB_NAME}" ] || continue
    aws transcribe delete-transcription-job \
      --transcription-job-name "${JOB_NAME}"
  done
fi

aws transcribe list-transcription-jobs \
  --job-name-contains "transcription-" \
  --query 'TranscriptionJobSummaries[*].TranscriptionJobName' \
  --output text | tr '\t' '\n'
```

最後の確認コマンドで何も表示されなければ削除完了です。もし`printf`の結果が空、または`None`なら、このチュートリアルで作成されたTranscribeジョブは現在残っていないため、この手順はそのままスキップできます。

## Lambda関数の削除

不要になったLambda関数は、以下のコマンドで削除します。

```bash
aws lambda delete-function --function-name "${FUNCTION_NAME}"
aws lambda list-functions --query 'Functions[*].FunctionName'
```

削除後、関数名が一覧に表示されなければ削除完了です。

## IAMロールとポリシーの削除

不要になったIAMロールとポリシーも忘れずに削除しましょう。

IAMリソースの削除には順序があり、まずポリシーをロールからデタッチしてから個別に削除する必要があります。ポリシーとロールは多対多の関係を持つことができるため、デタッチ後にそれぞれ削除します。

IAMポリシー名は、このセクションで初めて使います。IAMポリシーARNを再取得してから削除するため、ここでシェル変数として定義し、値を確認しておきます。

```bash
export POLICY_NAME="meeting-minutes-lambda-policy"
echo "IAMアクセス許可ポリシー名: ${POLICY_NAME}"

POLICY_ARN=$(aws iam list-policies \
  --scope Local \
  --query "Policies[?PolicyName=='${POLICY_NAME}'].Arn" \
  --output text)
echo "${POLICY_ARN}"
# 出力例: arn:aws:iam::123456789012:policy/meeting-minutes-lambda-policy
```

```bash
aws iam detach-role-policy --role-name "${ROLE_NAME}" --policy-arn "${POLICY_ARN}"
aws iam delete-role --role-name "${ROLE_NAME}"
aws iam delete-policy --policy-arn "${POLICY_ARN}"
aws iam list-roles --query 'Roles[*].RoleName'
aws iam list-policies --scope Local --query 'Policies[*].PolicyName'
```

削除後、本チュートリアルで作成したロール名やポリシー名が一覧に表示されなければ削除完了です。`--scope Local`パラメーターは自分のアカウントで作成したカスタムポリシーのみを一覧表示します。

## CloudWatchログの削除

Lambda関数が実行されるたびにCloudWatch Logsにログが記録されます。ロググループ名は`/aws/lambda/関数名`の形式になっています。

ただし、Lambda関数を一度も実行していない場合はロググループ自体がまだ作成されていません。その場合は削除対象がないため、この手順はスキップして問題ありません。

```bash
LOG_GROUP="/aws/lambda/${FUNCTION_NAME}"
echo "${LOG_GROUP}"

LOG_GROUP_EXISTS=$(aws logs describe-log-groups \
  --log-group-name-prefix "${LOG_GROUP}" \
  --query "length(logGroups[?logGroupName=='${LOG_GROUP}'])" \
  --output text)
echo "${LOG_GROUP_EXISTS}"
# 出力例: 1（存在する）または 0（存在しない）

if [ "${LOG_GROUP_EXISTS}" = "1" ]; then
  aws logs delete-log-group --log-group-name "${LOG_GROUP}"
fi

aws logs describe-log-groups \
  --log-group-name-prefix "${LOG_GROUP}" \
  --query 'logGroups[*].logGroupName'
```

最後の確認コマンドでロググループ名が一覧に表示されなければ削除完了です。`LOG_GROUP_EXISTS`が`0`だった場合は、ロググループが未作成だったため削除はスキップされています。

**補足:** AWS無料利用枠にも上限があるため、とくに複数のLambda関数を継続的に実行する環境では、不要なログデータの蓄積によるコスト増加に注意が必要です。削除後、Lambda関数の実行履歴やログデータはすべて失われ、復元できなくなるため、重要なログデータがある場合は事前にエクスポートしておきましょう。

以上の手順により、本チュートリアルで作成した主要なAWSリソースを削除できます。
