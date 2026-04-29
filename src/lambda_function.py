import boto3
import os
import uuid
import time
import json
from urllib.parse import unquote_plus
from botocore.exceptions import ClientError

s3_client = boto3.client('s3')
transcribe_client = boto3.client('transcribe')
bedrock_client = boto3.client(
    'bedrock-runtime',
    region_name=os.environ.get('AWS_REGION', 'ap-northeast-1')
)

MODEL_ID = 'global.anthropic.claude-haiku-4-5-20251001-v1:0'


def transcribe_audio(job_name, file_uri, language_code='ja-JP'):
    """
    Amazon Transcribeを使用して音声ファイルをテキストに変換する
    """
    try:
        print(f"文字起こしジョブを開始します: {job_name}, File: {file_uri}")
        transcribe_client.start_transcription_job(
            TranscriptionJobName=job_name,
            Media={'MediaFileUri': file_uri},
            MediaFormat=file_uri.split('.')[-1].lower(),
            LanguageCode=language_code
        )
        print(f"文字起こしジョブ開始リクエスト成功: {job_name}")

        # 完了するまで待機
        while True:
            try:
                job = transcribe_client.get_transcription_job(TranscriptionJobName=job_name)
                job_status = job['TranscriptionJob']['TranscriptionJobStatus']

                if job_status in ['COMPLETED', 'FAILED']:
                    print(f"文字起こしジョブ {job_name} の最終ステータス: {job_status}")
                    break

                print(f"文字起こしジョブ {job_name} のステータス: {job_status} (待機中...)")
                time.sleep(5)
            except ClientError as e:
                print(f"文字起こしジョブ {job_name} のステータス取得中にエラーが発生しました: {e.response['Error']['Code']} - {e.response['Error']['Message']}")
                job_status = 'FAILED'
                break

        if job_status == 'COMPLETED':
            transcript_uri = job['TranscriptionJob']['Transcript']['TranscriptFileUri']
            print(f"文字起こし結果URIを取得しました: {transcript_uri}")
            import urllib.request
            try:
                transcript_content = urllib.request.urlopen(transcript_uri).read().decode('utf-8')
                transcript_json = json.loads(transcript_content)
                result = transcript_json['results']['transcripts'][0]['transcript']
                print(f"文字起こし結果の取得成功: {job_name}")
                return result
            except urllib.error.URLError as e:
                print(f"文字起こし結果のダウンロード中にエラーが発生しました ({transcript_uri}): {e}")
                return None
            except json.JSONDecodeError as e:
                print(f"文字起こし結果のJSON解析中にエラーが発生しました ({transcript_uri}): {e}")
                return None
            except KeyError as e:
                print(f"文字起こし結果のJSON構造が予期しない形式です ({transcript_uri}): Missing key {e}")
                return None
        else:
            print(f"文字起こしジョブ {job_name} が正常に完了しませんでした。ステータス: {job_status}")
            if 'FailureReason' in job.get('TranscriptionJob', {}):
                print(f"失敗理由: {job['TranscriptionJob']['FailureReason']}")
            return None

    except ClientError as e:
        print(f"文字起こしジョブ {job_name} の開始中にAWS APIエラーが発生しました: {e.response['Error']['Code']} - {e.response['Error']['Message']}")
        return None
    except Exception as e:
        print(f"文字起こし処理 ({job_name}) 中に予期せぬエラーが発生しました: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def generate_minutes(transcript_text):
    """
    Amazon Bedrock（Claude Haiku 4.5）を使用して文字起こし結果から議事録を生成する
    """
    prompt = f"""以下は会議の文字起こし内容です。この内容をもとに、Markdown形式で議事録を作成してください。

## 出力形式

# 議事録

## 日時
（会議の日時が特定できれば記載、不明な場合は「不明」）

## 参加者
（発言から推定できる参加者名）

## 議題
（主な議題を箇条書き）

## 決定事項
（決定した事項を箇条書き）

## アクションアイテム
（担当者・内容・期限を含む行動計画）

## 議事内容
（主要な議論の要約）

---

## 文字起こし内容

{transcript_text}
"""
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}]
    })

    try:
        print(f"Bedrock で議事録を生成します。モデル: {MODEL_ID}")
        response = bedrock_client.invoke_model(modelId=MODEL_ID, body=body)
        result = json.loads(response['body'].read())
        minutes_text = result['content'][0]['text']
        print("議事録の生成が完了しました。")
        return minutes_text
    except ClientError as e:
        print(f"Bedrock の呼び出し中にエラーが発生しました: {e.response['Error']['Code']} - {e.response['Error']['Message']}")
        return None
    except Exception as e:
        print(f"議事録生成中に予期せぬエラーが発生しました: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def lambda_handler(event, context):
    print("Lambda関数開始! S3イベントの処理中...")
    processed_count = 0
    error_count = 0

    for record in event['Records']:
        bucket = None
        key = None
        try:
            bucket = record['s3']['bucket']['name']
            key = unquote_plus(record['s3']['object']['key'])

            print(f"処理対象ファイル: s3://{bucket}/{key}")

            supported_extensions = ('.amr', '.flac', '.m4a', '.mp3', '.mp4', '.ogg', '.webm', '.wav')
            if not key.lower().endswith(supported_extensions):
                print(f"サポートされていないファイル形式です: {key}。スキップします。")
                continue

            s3_uri = f"s3://{bucket}/{key}"
            job_name = f"transcription-{uuid.uuid4()}"

            print(f"文字起こし処理を開始します。JobName: {job_name}")
            transcript_text = transcribe_audio(job_name, s3_uri)

            if transcript_text is None:
                print(f"ファイル {key} の文字起こしに失敗したため、処理をスキップします。")
                error_count += 1
                continue

            print("議事録生成処理を開始します。")
            minutes_text = generate_minutes(transcript_text)

            if minutes_text is None:
                print(f"ファイル {key} の議事録生成に失敗したため、アップロード処理をスキップします。")
                error_count += 1
                continue

            output_key = f"{os.path.splitext(key)[0]}.md"
            # yourname-meeting-audio -> yourname-meeting-minutes
            output_bucket = (
                f"{bucket[:-len('-audio')]}-minutes"
                if bucket.endswith('-audio')
                else f"{bucket}-minutes"
            )

            tmp_file_path = f"/tmp/{uuid.uuid4()}.md"
            try:
                with open(tmp_file_path, 'w', encoding='utf-8') as f:
                    f.write(minutes_text)
                print(f"一時ファイルに書き込み完了: {tmp_file_path}")
            except IOError as e:
                print(f"一時ファイルへの書き込み中にエラーが発生しました ({tmp_file_path}): {e}")
                error_count += 1
                continue

            try:
                s3_client.upload_file(tmp_file_path, output_bucket, output_key)
                print(f"議事録をアップロードしました: s3://{output_bucket}/{output_key}")
                processed_count += 1
            except ClientError as e:
                print(f"S3へのアップロード中にエラーが発生しました (s3://{output_bucket}/{output_key}): {e.response['Error']['Code']} - {e.response['Error']['Message']}")
                error_count += 1
            except FileNotFoundError:
                print(f"S3へのアップロード中にエラーが発生しました: 一時ファイルが見つかりません ({tmp_file_path})")
                error_count += 1
            finally:
                if os.path.exists(tmp_file_path):
                    try:
                        os.remove(tmp_file_path)
                        print(f"一時ファイルを削除しました: {tmp_file_path}")
                    except OSError as e:
                        print(f"一時ファイルの削除中にエラーが発生しました ({tmp_file_path}): {e}")

        except KeyError as e:
            print(f"S3イベントレコードの形式が不正です。キーが見つかりません: {e}")
            error_count += 1
            continue
        except Exception as e:
            print(f"レコード処理中に予期せぬエラーが発生しました (Bucket: {bucket or 'N/A'}, Key: {key or 'N/A'}): {str(e)}")
            import traceback
            traceback.print_exc()
            error_count += 1
            continue

    print(f"Lambda関数終了。処理済み: {processed_count}件, エラー: {error_count}件")
