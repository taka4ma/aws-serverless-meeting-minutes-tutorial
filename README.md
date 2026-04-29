# AWSサーバーレス議事録自動生成チュートリアル

## 概要

このリポジトリは、Amazon S3・AWS Lambda・Amazon Transcribe・Amazon Bedrockを使って、
音声ファイルから議事録を自動生成するサーバーレスパイプラインを構築するためのチュートリアルです。

各ステップのドキュメントとサンプルコードを順番に進めることで、
環境準備からテスト、クリーンアップまで一連の流れを体験できます。

## 学習ステップ

チュートリアルは以下の6ステップで構成されています。

1. `tutorial-step1.md` - 環境準備
2. `tutorial-step2.md` - Amazon Bedrockの有効化
3. `tutorial-step3.md` - インフラ構築
4. `tutorial-step4.md` - Lambda関数のデプロイ
5. `tutorial-step5.md` - テストと検証
6. `tutorial-step6.md` - クリーンアップ

## プロジェクト構成

```text
/
├── README.md
├── tutorial-step1.md
├── tutorial-step2.md
├── tutorial-step3.md
├── tutorial-step4.md
├── tutorial-step5.md
├── tutorial-step6.md
├── package/
├── src/
│   └── lambda_function.py
└── aws-config/
     ├── dummyS3Event-template.json
     ├── policy-template.json
     └── trust-policy.json
```

## アーキテクチャ概要

```mermaid
sequenceDiagram
    User->>S3 Audio Bucket: 音声ファイルをアップロード
    S3 Audio Bucket->>Lambda: S3イベント通知
    Lambda->>Amazon Transcribe: 文字起こしジョブ開始
    Amazon Transcribe->>Lambda: 文字起こし結果
    Lambda->>Amazon Bedrock: 議事録生成リクエスト
    Amazon Bedrock->>Lambda: Markdown議事録
    Lambda->>S3 Minutes Bucket: 議事録ファイルを保存
```

このチュートリアルで構築するシステムでは、S3に音声ファイルをアップロードするだけで、
文字起こしから議事録生成までが自動で実行されます。

## ライセンス

このリポジトリは、文章とコードでライセンスを分けています。

- `README.md` と `tutorial-step*.md` は、Creative Commons Attribution 4.0 International（CC BY 4.0）です
- それ以外のファイルは、特記がない限りMIT Licenseです

詳細は以下を参照してください。

- `LICENSE`
- `LICENSE-DOCS`
- `LICENSE-CODE`
