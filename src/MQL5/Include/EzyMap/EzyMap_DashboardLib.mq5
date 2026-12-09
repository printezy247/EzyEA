//+------------------------------------------------------------------+
//|                                           EzyMap_DashboardLib.mq5|
//|                                                                    |
//| Generic on-chart dashboard include for MT5 EAs. Borrows the        |
//| "on-chart dashboard + evidence-graded claims" discipline from      |
//| researched repos (nyao_scalper_mt5, NexusTradingForexBot patterns).|
//| Pattern-only: no proprietary code copied.                          |
//|                                                                    |
//| Usage in your EA:                                                  |
//|   #include <EzyMap/DashboardLib.mq5>                               |
//|   EzyDashboard dash;                                               |
//|   dash.Init("MyEA v2", InpMagicNumber);                            |
//|   dash.SetMetric("WinRate", "52.4%");                              |
//|   dash.SetMetric("PF", "1.42");                                    |
//|   dash.Render();                                                   |
//+------------------------------------------------------------------+
#property copyright "EzyMap"
#property version   "1.0.0"
#property strict

#include <ChartObjects\ChartObjectsText.mqh>

class EzyDashboardMetric
   {
   public:
      string  name;
      string  value;
      color   color;
      int     y;
   };

class EzyDashboard
   {
   private:
      long          m_chart;
      int           m_idBase;
      int           m_count;
      string        m_title;
      ulong         m_magic;
      EzyDashboardMetric m_items[32];

   public:
      void Init(string title, ulong magic=0, int idBase=8000000)
         {
         m_chart   = ChartID();
         m_title   = title;
         m_magic   = magic;
         m_idBase  = idBase;
         m_count   = 0;
         }

      void Clear()
         {
         m_count = 0;
         for(int i=0; i<32; i++)
            {
            string objName = m_title + "_Dash_" + IntegerToString(i);
            ObjectDelete(m_chart, objName);
            }
         }

      void SetMetric(string name, string value, color c=clrNONE)
         {
         if(m_count >= 32) return;
         m_items[m_count].name  = name;
         m_items[m_count].value = value;
         m_items[m_count].color = c;
         m_items[m_count].y     = m_count;
         m_count++;
         }

      void Render(int x=10, int y=40, int width=260, int rowHeight=18)
         {
         Clear();
         // Header
         string header = m_title + (m_magic>0 ? " [magic:"+IntegerToString((int)m_magic)+"]" : "");
         DrawText(m_title + "_Hdr", header, x, y, 12, clrCornflowerBlue);
         y += rowHeight;
         // Divider
         DrawLine(m_title + "_Div", x, y, x + width, y, clrGray);
         y += 6;
         // Rows
         for(int i=0; i<m_count; i++)
            {
            string label = m_items[i].name + ":  " + m_items[i].value;
            color c = (m_items[i].color == clrNONE ? clrSilver : m_items[i].color);
            DrawText(m_title + "_Row" + IntegerToString(i), label, x, y, 11, c);
            y += rowHeight;
         }
         ChartRedraw();
         }

   private:
      void DrawText(string objName, string text, int x, int y, int size, color c)
         {
         ObjectDelete(m_chart, objName);
         ObjectCreate(m_chart, objName, OBJ_LABEL, 0, 0, 0);
         ObjectSetInteger(m_chart, objName, OBJPROP_XDISTANCE, x);
         ObjectSetInteger(m_chart, objName, OBJPROP_YDISTANCE, y);
         ObjectSetInteger(m_chart, objName, OBJPROP_COLOR, c);
         ObjectSetInteger(m_chart, objName, OBJPROP_FONTSIZE, size);
         ObjectSetString(m_chart, objName, OBJPROP_TEXT, text);
         }

      void DrawLine(string objName, int x1, int y1, int x2, int y2, color c)
         {
         ObjectDelete(m_chart, objName);
         ObjectCreate(m_chart, objName, OBJ_HLINE, 0, 0, 0);
         // Approximate a thin divider via a label of dashes instead (HLINE is horizontal only).
         ObjectDelete(m_chart, objName);
         ObjectCreate(m_chart, objName, OBJ_LABEL, 0, 0, 0);
         ObjectSetInteger(m_chart, objName, OBJPROP_XDISTANCE, x1);
         ObjectSetInteger(m_chart, objName, OBJPROP_YDISTANCE, y1);
         ObjectSetInteger(m_chart, objName, OBJPROP_COLOR, c);
         ObjectSetInteger(m_chart, objName, OBJPROP_FONTSIZE, 8);
         ObjectSetString(m_chart, objName, OBJPROP_TEXT, StringFill("-", 40));
         }
   };

//+------------------------------------------------------------------+
