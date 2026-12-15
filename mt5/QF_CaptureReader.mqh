//+------------------------------------------------------------------+
//| QF_CaptureReader.mqh                                             |
//| Leitor de captura verificada p/ replay offline (Chat 7749773368).|
//| Somente leitura: nenhuma funcao de ordem. Nao e EA concorrente:  |
//| o EA do Galego chama em OnInit/mode math calculations ou com     |
//| ativador de data ja aceita, SEM usar ticks do ativador como      |
//| fonte. Rotulo: replay de captura real offline, NAO backtest      |
//| nativo de fluxo.                                                 |
//|                                                                  |
//| Formato: scripts/qf_mt5_capture_serializer.py (qf-capture-v1).   |
//| Arquivo em MQL5/Files (ou Tester/Files no Testador). Preserva    |
//| ordem/multiplicidades/flags brutas; regressao de time_msc por    |
//| simbolo, contagem ou volume divergente do cabecalho reprovam.     |
//| Ingere causalmente em QFCausalFeatures (QF_CausalFeatures.mqh    |
//| deve ser incluido ANTES deste arquivo).                          |
//+------------------------------------------------------------------+
#property strict

struct QFCaptureStats {
   long   rows[2];
   long   volume_sum[2];
   long   rows_unknown_flags[2];
   long   first_time_msc[2];
   long   last_time_msc[2];
   long   regressions;
   long   parse_errors;
   long   shift_seconds;
   long   session_day;
   string capture_pin;
   string label;
};

string QF_HeaderValue(const string line, const string key) {
   string prefix = "#" + key + "=";
   if(StringFind(line, prefix) != 0) return "";
   return StringSubstr(line, StringLen(prefix));
}

// Le o arquivo serializado e ingere tick a tick, na ordem do arquivo
// (intercalacao causal do serializador). expected_pin vazio = sem
// conferencia externa; preenchido, divergencia reprova (fail-closed).
bool QF_ReadCapture(const string filename, QFCausalFeatures &features,
                    QFCaptureStats &stats, const string expected_pin) {
   for(int r = 0; r < 2; r++) {
      stats.rows[r] = 0; stats.volume_sum[r] = 0;
      stats.rows_unknown_flags[r] = 0;
      stats.first_time_msc[r] = 0; stats.last_time_msc[r] = 0;
   }
   stats.regressions = 0; stats.parse_errors = 0;
   stats.shift_seconds = 0; stats.session_day = 0;
   stats.capture_pin = ""; stats.label = "";
   long header_rows[2]; header_rows[0] = -1; header_rows[1] = -1;
   long header_volume[2]; header_volume[0] = -1; header_volume[1] = -1;
   bool seen_schema = false, seen_shift = false, seen_day = false;

   int handle = FileOpen(filename, FILE_READ | FILE_TXT | FILE_ANSI);
   if(handle == INVALID_HANDLE) return false;
   while(!FileIsEnding(handle)) {
      string line = FileReadString(handle);
      if(StringLen(line) == 0) continue;
      if(StringGetCharacter(line, 0) == '#') {
         if(line == "#qf-capture-v1") seen_schema = true;
         string v;
         v = QF_HeaderValue(line, "label");
         if(v != "") stats.label = v;
         v = QF_HeaderValue(line, "capture_pin");
         if(v != "") stats.capture_pin = v;
         v = QF_HeaderValue(line, "shift_seconds");
         if(v != "") { stats.shift_seconds = StringToInteger(v); seen_shift = true; }
         v = QF_HeaderValue(line, "session_day");
         if(v != "") { stats.session_day = StringToInteger(v); seen_day = true; }
         v = QF_HeaderValue(line, "mini_rows");
         if(v != "") header_rows[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_rows");
         if(v != "") header_rows[QF_FULL] = StringToInteger(v);
         v = QF_HeaderValue(line, "mini_volume");
         if(v != "") header_volume[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_volume");
         if(v != "") header_volume[QF_FULL] = StringToInteger(v);
         continue;
      }
      if(StringFind(line, "role,") == 0) continue;
      string p[];
      int n = StringSplit(line, ',', p);
      if(n != 10) { stats.parse_errors++; continue; }
      int role = (p[0] == "mini") ? QF_MINI
               : (p[0] == "full") ? QF_FULL : -1;
      if(role < 0) { stats.parse_errors++; continue; }
      long time_    = StringToInteger(p[2]);
      long time_msc = StringToInteger(p[3]);
      double bid    = StringToDouble(p[4]);
      double ask    = StringToDouble(p[5]);
      double last   = StringToDouble(p[6]);
      long volume   = StringToInteger(p[7]);
      double volume_real = StringToDouble(p[8]);
      long flags    = StringToInteger(p[9]);
      if(stats.rows[role] > 0 && time_msc < stats.last_time_msc[role])
         stats.regressions++;          // ordem nao reordenada aqui
      if(stats.rows[role] == 0) stats.first_time_msc[role] = time_msc;
      stats.last_time_msc[role] = time_msc;
      stats.rows[role]++;
      stats.volume_sum[role] += volume;
      if((flags & ~QF_KNOWN_MASK) != 0) stats.rows_unknown_flags[role]++;
      features.Ingest(role, time_, bid, ask, last, volume, time_msc,
                      flags, volume_real, stats.shift_seconds,
                      stats.session_day);
   }
   FileClose(handle);
   if(!seen_schema || !seen_shift || !seen_day) return false;
   if(stats.label != "replay_captura_real_offline_nao_backtest_nativo")
      return false;
   if(expected_pin != "" && expected_pin != stats.capture_pin)
      return false;
   if(stats.parse_errors > 0 || stats.regressions > 0) return false;
   for(int r = 0; r < 2; r++) {
      if(header_rows[r] < 0 || header_rows[r] != stats.rows[r])
         return false;
      if(header_volume[r] < 0 || header_volume[r] != stats.volume_sum[r])
         return false;
   }
   return true;
}

// Linhas p/ comparador Python (igualdade exata vs manifesto):
// capture,role,rows,volume_sum,rows_unknown_flags,first_time_msc,
// last_time_msc,regressions,parse_errors
string QF_FormatCaptureStats(const QFCaptureStats &stats) {
   string out = "";
   for(int r = 0; r < 2; r++) {
      out += "capture," + ((r == QF_MINI) ? "mini" : "full") + "," +
             IntegerToString(stats.rows[r]) + "," +
             IntegerToString(stats.volume_sum[r]) + "," +
             IntegerToString(stats.rows_unknown_flags[r]) + "," +
             IntegerToString(stats.first_time_msc[r]) + "," +
             IntegerToString(stats.last_time_msc[r]) + "," +
             IntegerToString(stats.regressions) + "," +
             IntegerToString(stats.parse_errors);
      if(r == 0) out += "\n";
   }
   return out;
}

// Emite a grade completa de bins/tracks (observavel 21 + bracos
// 4/7/14/27) no CSV do comparador Python. Grade completa e
// deterministica; o comparador com --mql5-all-bins confronta o
// universo esperado e reporta os extras da grade. Abstencoes e
// lado vem das funcoes causais originais; nenhum vetor fabricado.
int QF_EmitAllVectors(QFCausalFeatures &features, const double tick,
                      const int file_handle) {
   string tracks[4] = {"mini_original", "paired_original",
                       "mini_extended", "paired_extended"};
   int written = 0;
   for(int k = QF_START_SEC; k + 21 < QF_END_SEC; k += 10) {
      double obs[];
      ENUM_QF_ABSTAIN ab = features.ObservableFeatures(k, tick, obs);
      if(ab != QF_OK) ArrayResize(obs, 0);
      FileWriteString(file_handle,
         features.FormatVector(k, "observable", 0, (int)ab, obs) + "\n");
      written++;
      int side = 0;
      ENUM_QF_ABSTAIN cand = features.Candidate(k, side);
      for(int arm = 0; arm < 4; arm++) {
         double x[];
         ENUM_QF_ABSTAIN a = cand;
         if(cand == QF_OK) {
            a = features.ArmFeatures(arm, k, side, x);
            if(a != QF_OK) ArrayResize(x, 0);
         } else {
            ArrayResize(x, 0);
            // not_candidate/no_mini_bin/end_of_window da grade; lado 0
            side = 0;
         }
         FileWriteString(file_handle,
            features.FormatVector(k, tracks[arm], side, (int)a, x) + "\n");
         written++;
      }
   }
   return written;
}
//+------------------------------------------------------------------+
