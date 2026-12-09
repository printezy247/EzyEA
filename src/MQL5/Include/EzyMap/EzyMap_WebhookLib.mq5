//+------------------------------------------------------------------+
//|                                             EzyMap_WebhookLib.mq5|
//|                                                                    |
//| MQL5 include: POST EA trade/events to the EzyEA webhook receiver   |
//| via WebRequest(). Pairs with rnd/server/webhook_receiver.py        |
//| (stdlib) or webhook_receiver_fastapi.py.                           |
//|                                                                    |
//| Usage in your EA:                                                  |
//|   #include <EzyMap/EventLib.mq5>                                   |
//|   #include <EzyMap/WebhookLib.mq5>                                 |
//|                                                                    |
//|   input bool   InpEzyWebhookEnabled = false;                       |
//|   input string InpEzyWebhookURL     = "http://127.0.0.1:8080/event";|
//|                                                                    |
//|   EzyWebhookHook hook;                                             |
//|   hook.Init(InpEzyWebhookURL, MagicNumber, InpEzyWebhookEnabled);  |
//|   hook.Post("ENTRY", "ticket=123 buy 0.10 @ 67120");               |
//+------------------------------------------------------------------+
#property copyright "EzyMap"
#property version   "1.0.0"
#property strict

#include <EzyMap/EventLib.mq5>

class EzyWebhookHook : EzyEventLogger
   {
   private:
      string  m_url;
      bool    m_enabled;

   public:
      void Init(string url, ulong magic, string prefix="EA_Events",
                bool enabled=false)
         {
         // Init the base event logger (writes JSONL locally too).
         EzyEventLogger::Init(magic, prefix, true);
         m_url     = url;
         m_enabled = enabled;
         }

      void Enable(bool v=true) { m_enabled = v; }

      // Post one event to the webhook receiver AND to the local JSONL log.
      void Post(string code, string msg)
         {
         // Always write to local JSONL (base class honors its own enabled flag).
         EzyEventLogger::Write(code, msg);

         if(!m_enabled || m_url == "") return;

         string payload = StringFormat(
            "{\"ts\":\"%s %s\",\"symbol\":\"%s\",\"magic\":%I64u,\"code\":\"%s\",\"msg\":\"%s\"}",
            TimeToString(TimeCurrent(), TIME_DATE),
            TimeToString(TimeCurrent(), TIME_MINUTES|TIME_SECONDS),
            _Symbol, m_magic, code, EscapeJSON(msg));

         string headers = "Content-Type: application/json\r\n";
         string response = "";
         int    retcode  = WebRequest("POST", m_url, headers, payload, response);

         if(retcode != 200)
            {
            PrintFormat("EzyWebhookHook: WebRequest retcode=%d response=%s",
                        retcode, StringLen(response)>200 ? StringSubstr(response,0,200) : response);
            }
         }

   private:
      string EscapeJSON(string s)
         {
         string r = s;
         StringReplace(r, "\\", "\\\\");
         StringReplace(r, "\"", "\\\"");
         StringReplace(r, "\n", "\\n");
         StringReplace(r, "\r", "\\r");
         StringReplace(r, "\t", "\\t");
         return r;
         }
   };

//+------------------------------------------------------------------+
