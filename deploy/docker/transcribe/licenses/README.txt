Licence texts of the wheels of the transcription service that ship none (deploy/docker/transcribe/requirements.txt).
They are copied into the image under /service/licenses. Unchanged copies of the sources below.

primePy 1.3         MIT          https://raw.githubusercontent.com/janaindrajit/primePy/master/LICENSE
                                 (the repository has no tags; the file was last changed on 2018-05-29, before the
                                 upload of release 1.3 on PyPI the same day)

CrispASR, the transcription program built from source in the image's first stage (transcribe/Dockerfile), brings its
own texts: its LICENSE (MIT), its THIRD_PARTY_NOTICES.txt (ggml, llamafile/sgemm and the other parts it contains)
and the LICENSE of its ggml; the image keeps them under /opt/crispasr/licenses. Checked 2026-12-12: every wheel of
requirements.txt and requirements-cpu.txt except primePy ships its own licence file.
