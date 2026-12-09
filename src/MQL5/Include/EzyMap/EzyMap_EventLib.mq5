//+------------------------------------------------------------------+
//|                                              EzyMap_EventLib.mq5 |
//|                                                                    |
//| Generic EA event-logging include. Any MT5 EA can #include this and |
//| emit one JSONL line per event using the contract in                |
//| rnd/schema/EA_EVENT_SCHEMA.md                                      |
//| (ts, symbol, magic, code, msg).                                    |
//|                                                                    |
//| Usage in your EA:                                                  |
//|   #include <EzyMap/EventLib.mq5>                                   |
//|   EzyEventLogger logger;                                           |
//|   logger.Init(MagicNumber, "MyEA_Events");                        |
//|   logger.Write("ENTRY", "ticket=123 buy 0.10 @ 67120");           |
//+------------------------------------------------------------------+
#property copyright "EzyMap"
#property version   "1.0.0"
#property strict

#include <stdio.mqh>

class EzyEventLogger
   {
   private:
      ulong          m_magic;
      string         m_prefix;
      string         m_filename;
      bool           m_enabled;
      int            m_handle;

   public:
      void Init(ulong magic, string prefix="EA_Events", bool enabled=true)
         {
         m_magic   = magic;
         m_prefix  = prefix;
         m_enabled = enabled;
         m_handle  = -1;
         m_filename = m_prefix + "_" + _Symbol + "_Events_" + TimeToString(TimeCurrent(), TIME_DATE) + ".jsonl";
         }

      // Toggle at runtime (mirrors InpEzyJsonEventLog input pattern).
      void Enable(bool v=true) { m_enabled = v; }

      void Write(string code, string msg)
         {
         if(!m_enabled) return;
         string ts  = TimeToString(TimeCurrent(), TIME_DATE|TIME_MINUTES|TIME_SECONDS);
         string esc = EscapeJSON(msg);
         string line = StringFormat(
            "{\"ts\":\"%s %s\",\"symbol\":\"%s\",\"magic\":%I64u,\"code\":\"%s\",\"msg\":\"%s\"}\n",
            TimeToString(TimeCurrent(), TIME_DATE),
            TimeToString(TimeCurrent(), TIME_MINUTES|TIME_SECONDS),
            _Symbol, m_magic, code, esc);
         AppendToFile(line);
         }

   private:
      string EscapeJSON(string s)
         {
         // Minimal JSON escaping for the fields we control.
         string r = s;
         StringReplace(r, "\\", "\\\\");
         StringReplace(r, "\"", "\\\"");
         StringReplace(r, "\n", "\\n");
         StringReplace(r, "\r", "\\r");
         StringReplace(r, "\t", "\\t");
         return r;
         }

      void AppendToFile(string line)
         {
         string path = "Common\\Files\\" + m_filename;
         int fh = FileOpen(path, FILE_CSV|FILE_WRITE|FILE_COMMON|FILE_ANSI);
         if(fh > 0)
            {
            FileSeek(fh, 0, FILE_END);
            int written = FileWriteString(fh, line);
            FileClose(fh);
            }
         }
   };

//+------------------------------------------------------------------+
//| Convenience globals so an EA can log without holding the object.   |
//+------------------------------------------------------------------+
EzyEventLogger g_ezy_event_logger;

void EzyLogEvent(string code, string msg)
   {
   g_ezy_event_logger.Write(code, msg);
   }

//+------------------------------------------------------------------+
