# Third-party code in rvc_worker

`synth.py`, `rmvpe.py` and parts of `pipeline.py` are adapted from **rvc-python**
(https://github.com/daswer123/rvc-python), which in turn is based on
**RVC-Project / Retrieval-based-Voice-Conversion-WebUI**
(https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI, MIT License).
The changes made for RTTS are listed at the top of each file.

`hubert.py` is a new implementation of the HuBERT / ContentVec network that RVC uses; it loads the weights of the
RVC project's `hubert_base.pt` and gives the same features as fairseq's model (checked against the Hugging Face
`transformers` implementation of HuBERT on the same weights).

The base model weights (`hubert_base.pt`, `rmvpe.pt`) are downloaded by `setup_models.py` from the RVC project's
Hugging Face repository (https://huggingface.co/lj1995/VoiceConversionWebUI), pinned to one commit.

## rvc-python license

```
MIT License

Copyright (c) 2023 Danil Boldyrev

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

For the RVC project's own license, see
https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/main/LICENSE
