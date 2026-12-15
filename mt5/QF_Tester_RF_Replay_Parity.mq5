// Stage B: private fixed-vector inference parity; does not reconstruct tick features.
// Reference: scripts/qf_mt5_calibration_shadow.py (_predict), commit 6a10d3d3.
#property strict
struct QfNode {
   int feature;       // -1 for leaf
   int left;
   int right;
   double threshold;
   double n0;
   double n1;
};
bool QfProbability(const QfNode &nodes[],const int &offsets[],
                   const double &features[],double &p)
{
   p=-1.0;
   const int n=ArraySize(nodes), nt=ArraySize(offsets)-1, nf=ArraySize(features);
   if(n<1 || nt<1 || nf<1 || offsets[0]!=0 || offsets[nt]!=n)
      return false;
   float x[];
   if(ArrayResize(x,nf)!=nf) return false;
   for(int k=0;k<nf;k++){
      if(!MathIsValidNumber(features[k])) return false;
      x[k]=(float)features[k];
      if(!MathIsValidNumber((double)x[k])) return false;
   }
   double sum=0.0;
   for(int t=0;t<nt;t++){
      int a=offsets[t], b=offsets[t+1], i=a;
      if(a<0 || b<=a || b>n) return false;
      bool resolved=false;
      for(int step=0;step<b-a;step++){
         if(i<a || i>=b) return false;
         int f=nodes[i].feature;
         if(f==-1){
            double c0=nodes[i].n0, c1=nodes[i].n1, den=c0+c1;
            if(!MathIsValidNumber(den)||c0<0||c1<0||den<=0) return false;
            sum+=c1/den;
            resolved=true;
            break;
         }
         if(f<0||f>=nf||!MathIsValidNumber(nodes[i].threshold)) return false;
         // The serialized child indices are absolute; tree offsets bound traversal.
         i=((double)x[f]<=nodes[i].threshold)?nodes[i].left:nodes[i].right;
      }
      if(!resolved) return false;
   }
   p=sum/nt;
   return true;
}

// Loads the VM-local binary from qf_mt5_native_parity_pack.py.
// Local Strategy Tester agents only: this file contains private weights.
#property tester_file "qf_rf_parity_v1.bin"

int QfReadInt(const int h) { return FileReadInteger(h,INT_VALUE); }
bool QfRoom(const int h,const ulong bytes)
{
   ulong pos=FileTell(h), size=FileSize(h);
   return pos<=size && bytes<=size-pos;
}
int QfDecision(const int arm,const double p,const double cut)
{
   if(arm==0) return MathMax(p,1.0-p)<cut ? 0 : (p>=0.5 ? 1 : -1);
   // Correctness probability of the supplied side; never invert the side.
   return p>=cut ? 1 : 0;
}
bool QfRun(const int h)
{
   const double eps=1.0e-12;
   double cuts[4]={0.60,0.65,0.70,0.75};
   int dims[5]={21,4,7,14,27}, counts[5]={1708,1337,1014,1337,1014};
   if(!QfRoom(h,8)||QfReadInt(h)!=0x51465231||QfReadInt(h)!=5) return false;
   int all_ok=0, all_gate_mismatch=0, all_probability_mismatch=0;
   for(int arm=0;arm<5;arm++){
      if(!QfRoom(h,20)) return false;
      int ident=QfReadInt(h), dim=QfReadInt(h), nt=QfReadInt(h), nn=QfReadInt(h), nr=QfReadInt(h);
      if(ident!=arm||dim!=dims[arm]||nr!=counts[arm]||nt<1||nt>2000||nn<nt||nn>5000000)
         return false;
      if(!QfRoom(h,4*(ulong)(nt+1)+36*(ulong)nn+8*(ulong)nr*(ulong)(dim+1)))
         return false;
      int off[];
      QfNode nodes[];
      double x[];
      if(ArrayResize(off,nt+1)!=nt+1||ArrayResize(nodes,nn)!=nn||ArrayResize(x,dim)!=dim)
         return false;
      for(int t=0;t<=nt;t++) off[t]=QfReadInt(h);
      for(int n=0;n<nn;n++){
         nodes[n].feature=QfReadInt(h); nodes[n].left=QfReadInt(h); nodes[n].right=QfReadInt(h);
         nodes[n].threshold=FileReadDouble(h); nodes[n].n0=FileReadDouble(h); nodes[n].n1=FileReadDouble(h);
      }
      int ok=0, mismatches=0, gates=0;
      double maximum=0.0;
      for(int row=0;row<nr;row++){
         for(int k=0;k<dim;k++) x[k]=FileReadDouble(h);
         double ref=FileReadDouble(h), p=-1.0;
         if(!MathIsValidNumber(ref)||ref<0||ref>1||!QfProbability(nodes,off,x,p)) return false;
         double delta=MathAbs(p-ref);
         maximum=MathMax(maximum,delta);
         if(delta>eps) mismatches++; else ok++;
         for(int k=0;k<4;k++) if(QfDecision(arm,p,cuts[k])!=QfDecision(arm,ref,cuts[k])) gates++;
      }
      PrintFormat("QF_PARITY_ARM id=%d vectors=%d max_abs_error=%.16g p_mismatch=%d gate_mismatch=%d",arm,nr,maximum,mismatches,gates);
      all_ok+=ok;
      all_probability_mismatch+=mismatches;
      all_gate_mismatch+=gates;
   }
   if(FileTell(h)!=FileSize(h)) return false;
   PrintFormat("QF_PARITY_DONE vectors=%d p_mismatch=%d gate_mismatch=%d orders=0",all_ok+all_probability_mismatch,all_probability_mismatch,all_gate_mismatch);
   return all_ok==6410&&all_gate_mismatch==0;
}
int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER)) return INIT_FAILED;
   int h=FileOpen("qf_rf_parity_v1.bin",FILE_READ|FILE_BIN);
   if(h==INVALID_HANDLE){PrintFormat("QF_PARITY_FILE_UNAVAILABLE error=%d",GetLastError());return INIT_FAILED;}
   bool ok=QfRun(h);
   FileClose(h);
   if(!ok) Print("QF_PARITY_FAILED");
   return ok?INIT_SUCCEEDED:INIT_FAILED;
}
void OnTick() {}
