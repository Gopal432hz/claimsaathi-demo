import sys, json, base64, urllib.request, subprocess
key=open("/home/sandbox/.vault/bolkhata-gemini-fictional-evaluation-key-6a2149/password").read().strip()
text, out = sys.argv[1], sys.argv[2]
body={"contents":[{"parts":[{"text":text}]}],"generationConfig":{"responseModalities":["AUDIO"],"speechConfig":{"voiceConfig":{"prebuiltVoiceConfig":{"voiceName":sys.argv[3] if len(sys.argv)>3 else "Kore"}}}}}
r=urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent",json.dumps(body).encode(),{"content-type":"application/json","x-goog-api-key":key})
d=json.loads(urllib.request.urlopen(r,timeout=60).read())
pcm=base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
open("/tmp/s24.pcm","wb").write(pcm)
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","s16le","-ar","24000","-ac","1","-i","/tmp/s24.pcm","-f","s16le","-ar","16000","-ac","1",out])
print(len(pcm))
