# AWS Lambda + Amazon Transcribe + Amazon Bedrock 学習 STEP 3: インフラ構築

## 概要

このステップでは、議事録自動生成システムに必要なS3バケットとIAMロールを構築します。すべての操作はAWS CLIで行います。

Lambda関数のデプロイとS3トリガーの設定はSTEP 4で行います。このステップで構築するリソースは以下のとおりです。

| リソース | 用途 |
|---------|------|
| S3バケット（`{prefix}-audio`） | 音声ファイルのアップロード先（Lambdaのトリガー） |
| S3バケット（`{prefix}-minutes`） | 生成された議事録（Markdown）の保存先 |
| IAMロール | Lambda関数に付与する実行権限 |

## S3バケットの作成

音声ファイルのアップロード先と議事録ファイルの保存先として、2つのS3バケットを作成します。

### バケット名の有効性確認

S3バケット名はAWS全体でグローバルに一意である必要があるため、バケット作成前に名前の有効性を確認することが重要です。まずはSTEP 1で設定したリージョン環境変数と、以降のS3操作で繰り返し使用するバケット名プレフィックスを定義します。

```bash
export PREFIX="yourname-meeting"   # 任意の一意な文字列に変更してください
export AWS_DEFAULT_REGION=ap-northeast-1
echo "バケット名プレフィックス: ${PREFIX}"
echo "AWSリージョン: ${AWS_DEFAULT_REGION}"

aws s3api head-bucket --bucket "${PREFIX}-audio"
aws s3api head-bucket --bucket "${PREFIX}-minutes"
```

**補足:** `PREFIX`はS3バケット名に使われます。英小文字・数字・ハイフンのみ使用可能です。

コマンド実行結果の解釈:
- 404エラーが返ってくる場合（例: `An error occurred (404) when calling the HeadBucket operation: Not Found`）:  
  → このバケット名はまだ誰にも使用されておらず、作成可能です。
- エラーが表示されず、そのままコマンドが終了する場合:  
  → バケットがすでに存在し、あなたがアクセス権限を持っています。
- 403エラーが返ってくる場合（例: `An error occurred (403) when calling the HeadBucket operation: Forbidden`）:  
  → バケットはすでに存在しますが、あなたにはアクセス権限がありません。

バケット名が有効であるためには、「404」エラーが返ってくることが望ましいです。これは、そのバケット名がAWS全体で使用されていないことを意味します。

**バケット名がすでに使用されている場合の対処方法**

バケット名がすでに使用されている場合は、別の`PREFIX`値を設定してください。

```bash
# 例: タイムスタンプを使う
export PREFIX="$(date +%Y%m%d)-meeting"
echo "バケット名プレフィックス: ${PREFIX}"
```

### 音声ファイル用バケットの作成

`--create-bucket-configuration LocationConstraint`オプションに`${AWS_DEFAULT_REGION}`を指定することで、バケットを目的のリージョンに作成できます。このオプションを指定しない場合、バケットはデフォルトリージョン（us-east-1）に作成されます。

```bash
# 音声ファイル用バケット（Lambdaのトリガー元）
aws s3api create-bucket \
  --bucket "${PREFIX}-audio" \
  --region "${AWS_DEFAULT_REGION}" \
  --create-bucket-configuration LocationConstraint="${AWS_DEFAULT_REGION}"
```

### 議事録ファイル用バケットの作成

続いて、議事録ファイル用バケットを作成します。

```bash
# 議事録ファイル用バケット（Lambdaの出力先）
aws s3api create-bucket \
  --bucket "${PREFIX}-minutes" \
  --region "${AWS_DEFAULT_REGION}" \
  --create-bucket-configuration LocationConstraint="${AWS_DEFAULT_REGION}"
```

### バケット作成後の確認

以下のコマンドでバケットが正常に作成されたことを確認します。

```bash
aws s3 ls | grep "${PREFIX}"
# 出力例:
# 2026-04-12 10:00:00 yourname-meeting-audio
# 2026-04-12 10:00:00 yourname-meeting-minutes
```

### S3バケットのセキュリティ設定の確認

本チュートリアルで作成するバケットは、Lambda関数からのアクセスのみを想定しているため、バケットレベルでBlock Public Accessを有効にしておきます。S3はアカウントレベルでの設定もあるため、参考情報としてアカウントレベルの状態も確認しておきます。

```bash
# 音声ファイル用バケットのパブリックアクセスブロック設定を確認
aws s3api get-public-access-block --bucket "${PREFIX}-audio"

# 議事録ファイル用バケットのパブリックアクセスブロック設定を確認
aws s3api get-public-access-block --bucket "${PREFIX}-minutes"

# アカウントレベルのパブリックアクセスブロック設定を確認
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
echo "${ACCOUNT_ID}"

aws s3control get-public-access-block \
  --account-id "${ACCOUNT_ID}"
```

期待する状態は次のとおりです。

- バケットレベルの2つのコマンドで、`PublicAccessBlockConfiguration`の`BlockPublicAcls`・`IgnorePublicAcls`・`BlockPublicPolicy`・`RestrictPublicBuckets`がすべて`true`になっている
- アカウントレベルのコマンドで同じ4項目が`true`になっていれば、アカウント全体でも同様の保護が有効になっている

アカウントレベルの確認コマンドで、次のようなエラーが表示されることがあります。

```text
An error occurred (NoSuchPublicAccessBlockConfiguration) when calling the GetPublicAccessBlock operation: The public access block configuration was not found
```

このエラーは、アカウントレベルのBlock Public Access設定がまだ作成されていないことを意味します。この場合でも、バケットレベルで4項目が有効であれば、このチュートリアルで使用する2つの非公開バケットは保護された状態で進められます。

**補足:** アカウントレベルのBlock Public Accessを有効化すると、同じAWSアカウント内のほかのS3バケットにも影響します。アカウント全体の設定は、必要に応じて判断してください。

## IAMポリシーとIAMロールの作成

Lambda関数がS3バケットにアクセスし、Amazon TranscribeやAmazon Bedrockを使用するためには、適切な権限が必要です。このセクションでは、Lambda関数に必要な権限を持つIAMアクセス許可ポリシーを作成し、それをLambda実行ロールにアタッチする方法を説明します。

### IAMポリシーとIAMロールの基本

AWS環境では、権限は次のように管理されています：

1. **IAMアクセス許可ポリシー(Permission Policy)**:「何ができるか」を定義するJSON形式のドキュメント
   - 例：「S3バケットからファイルを読み取れる」「Transcribeジョブを開始できる」

2. **IAM信頼ポリシー(Trust Policy)**:「誰がそのロールを引き受けることができるか」を定義するJSON形式のドキュメント
   - 例：「LambdaサービスがこのロールをAssumeRoleできる」

3. **IAMロール**: IAM信頼ポリシーとIAMアクセス許可ポリシーの組み合わせ
   - IAM信頼ポリシー:「誰が」ロールを引き受けられるか
   - IAMアクセス許可ポリシー: ロールを引き受けた「誰が」「何ができるか」

4. **権限の付与**: アクセス許可ポリシーをロールにアタッチすることで、そのロールを引き受けるサービスに権限が付与される
   - 例：Lambda関数実行ロールにS3アクセス許可ポリシーをアタッチ → Lambda関数がS3を操作可能になる

Lambda関数は、アタッチされたIAMロールを通じて必要な操作権限を取得します。

### IAMリソース名を定義する

このあとの手順では、IAMアクセス許可ポリシー名とIAMロール名を繰り返し使用します。先にシェル変数として定義しておくと、コマンドをそのまま実行しやすくなります。

```bash
export ROLE_NAME="meeting-minutes-lambda-role"
export POLICY_NAME="meeting-minutes-lambda-policy"
echo "IAMロール名: ${ROLE_NAME}"
echo "IAMアクセス許可ポリシー名: ${POLICY_NAME}"
```

### IAMアクセス許可ポリシーを確認する

AWSではIAMアクセス許可ポリシーをJSON形式で定義します。このチュートリアルでは、`aws-config/policy-template.json`をコピーして`aws-config/policy.json`を作成し、そこへ実際に作成したS3バケットARNを埋め込みます。こうすることで、このチュートリアルで作成した2つのバケットだけに権限を絞れます。

```bash
# IAMアクセス許可ポリシー定義の内容確認
cat aws-config/policy-template.json
```

このアクセス許可ポリシーファイルでは、Lambda実行に必要な以下の権限を定義しています：

1. **CloudWatchログの書き込み権限**:
   - `logs:PutLogEvents`・`logs:CreateLogGroup`・`logs:CreateLogStream`: Lambda関数が実行ログを出力するために必要です。

2. **S3の利用権限**:
   - `s3:GetObject`: 音声バケットから音声ファイルを取得するために必要です。
   - `s3:PutObject`: 議事録バケットに生成した議事録を保存するために必要です。

3. **Amazon Transcribeの利用権限**:
   - `transcribe:StartTranscriptionJob`: 文字起こしジョブを開始するために必要です。
   - `transcribe:GetTranscriptionJob`: 文字起こしジョブのステータスを確認するために必要です。

4. **Amazon Bedrockの利用権限**:
   - `bedrock:InvokeModel`: 議事録生成のためにBedrockモデルを呼び出すために必要です。
   - このチュートリアルではClaude Haiku 4.5をグローバル推論プロファイル経由で呼び出すため、推論プロファイル自体への権限と、推論先として使われる基盤モデルへの権限の両方を定義しています。

本チュートリアルでは、Lambda関数に対してCloudWatchログ書き込み・S3の入出力・Transcribe操作・Bedrock操作に必要な権限を付与します。

### IAMアクセス許可ポリシーファイルを作成する

`policy-template.json`には、S3バケットARNのプレースホルダーが入っています。先にテンプレートをコピーして`policy.json`を作成し、そのあとで実際のARNを埋め込みます。

```bash
# テンプレートをコピー
cp aws-config/policy-template.json aws-config/policy.json

SOURCE_BUCKET_ARN="arn:aws:s3:::${PREFIX}-audio/*"
DESTINATION_BUCKET_ARN="arn:aws:s3:::${PREFIX}-minutes/*"
echo "${SOURCE_BUCKET_ARN}"
echo "${DESTINATION_BUCKET_ARN}"

# S3バケットARNを置換
sed -i "" "s|SOURCE_BUCKET_ARN|${SOURCE_BUCKET_ARN}|g" aws-config/policy.json
sed -i "" "s|DESTINATION_BUCKET_ARN|${DESTINATION_BUCKET_ARN}|g" aws-config/policy.json

# テンプレートとの差分を確認
diff -u aws-config/policy-template.json aws-config/policy.json
```

### IAMアクセス許可ポリシーを作成する

IAMアクセス許可ポリシーを作成するためには、以下のコマンドを実行します。このコマンドは、直前に作成した`aws-config/policy.json`を使ってポリシーを作成します。

```bash
# ポリシーを作成し、ARNを環境変数に格納する
POLICY_ARN=$(aws iam create-policy \
  --policy-name "${POLICY_NAME}" \
  --policy-document file://aws-config/policy.json \
  --query 'Policy.Arn' \
  --output text)

echo "${POLICY_ARN}"
# 出力例: arn:aws:iam::123456789012:policy/meeting-minutes-lambda-policy
```

### IAM信頼ポリシーを確認する

AWSではIAM信頼ポリシーもJSONで定義します。このチュートリアルでは、aws-configディレクトリにあるtrust-policy.jsonファイルを使用します。この信頼ポリシーは、どのサービスがIAMロールを引き受けられるかを定義しています。

```bash
# IAM信頼ポリシー定義ファイルの内容確認
cat aws-config/trust-policy.json
```

この信頼ポリシーは、`"Service": "lambda.amazonaws.com"`を指定することで、Lambdaサービスのみがこのロールを引き受けられる（AssumeRole）よう定義しています。これにより、Lambda実行環境以外がこのロールを使用できないという厳密な境界が確立されます。

### IAMロールを作成する

先述のIAM信頼ポリシーは、IAMロール作成時に指定して適用します。以下のコマンドを実行してIAMロールを作成します。このロールは、Lambda関数が実行時に引き受けるアイデンティティとなります。

```bash
# IAMロール作成と信頼ポリシー適用
aws iam create-role \
  --role-name "${ROLE_NAME}" \
  --assume-role-policy-document file://aws-config/trust-policy.json

# 作成したロールのARNを取得
ROLE_ARN=$(aws iam get-role --role-name "${ROLE_NAME}" --query 'Role.Arn' --output text)

# ARN検証
echo "${ROLE_ARN}"
# 出力例: arn:aws:iam::123456789012:role/meeting-minutes-lambda-role
```

### ロールへアクセス許可ポリシーをアタッチする

IAMロールに先ほど作成したIAMアクセス許可ポリシーをアタッチします。これにより、Lambda関数がS3バケットへのアクセスとTranscribe・Bedrockサービスの利用に必要な権限を取得します。

```bash
aws iam attach-role-policy \
  --role-name "${ROLE_NAME}" \
  --policy-arn "${POLICY_ARN}"
```

これにより、Lambda関数の実行に必要な権限を持つIAMロールが準備できました。このロールを使用することで、Lambda関数は必要なAWSリソースにアクセスできるようになります。

## テスト用音声ファイルをS3バケットへアップロードする

[STEP 1: 環境準備](./tutorial-step1.md)で準備した音声ファイルを、作成したS3バケットにアップロードします。

```bash
AUDIO_FILE="./test-meeting.mp3"   # 例。実際にアップロードする音声ファイル名に置き換えてください
aws s3 cp $AUDIO_FILE "s3://${PREFIX}-audio/"
```

アップロード後、以下のコマンドでバケット内にファイルが存在することを確認します。

```bash
aws s3 ls "s3://${PREFIX}-audio/"
# 出力例:
# 2026-04-12 10:00:00        XXXXX test-meeting.mp3
```

`test-meeting.mp3`はあくまで例です。実際には、STEP 1で用意した音声ファイルの名前が表示されればアップロード成功です。

## 次のステップ

S3バケットとIAMロールの構築が完了しました。次は「[STEP 4: コードの確認とLambda関数のデプロイ](./tutorial-step4.md)」に進みましょう。
