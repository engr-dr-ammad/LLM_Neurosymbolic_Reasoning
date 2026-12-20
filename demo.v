module selector(input req, spare, mode, output y);
  assign y = mode ? req : spare;
endmodule
module top(input req, spare, mode, mask, output ack, cancelled, alternate);
  wire y;
  selector u_ctrl(req, spare, mode, y);
  selector u_alt(spare, req, mode, alternate);
  assign ack = y ^ mask;
  assign cancelled = y ^ y;
endmodule
