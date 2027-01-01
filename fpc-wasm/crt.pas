{ Unité crt minimale pour la cible wasm32-wasip1 (site tpnote).
  Le vrai crt n'existe pas pour WASI : ces procédures n'ont pas d'effet à l'écran,
  pour que les programmes avec « uses crt » compilent et s'exécutent comme en TP. }
unit crt;

interface

const
  Black = 0; Blue = 1; Green = 2; Cyan = 3; Red = 4; Magenta = 5; Brown = 6; LightGray = 7;
  DarkGray = 8; LightBlue = 9; LightGreen = 10; LightCyan = 11; LightRed = 12;
  LightMagenta = 13; Yellow = 14; White = 15; Blink = 128;
  BW40 = 0; CO40 = 1; BW80 = 2; CO80 = 3; Mono = 7;

var
  TextAttr : byte = LightGray;
  CheckBreak : boolean = true;
  DirectVideo : boolean = false;

procedure ClrScr;
procedure ClrEol;
procedure DelLine;
procedure InsLine;
procedure GotoXY(x, y : integer);
function WhereX : integer;
function WhereY : integer;
procedure TextColor(couleur : byte);
procedure TextBackground(couleur : byte);
procedure HighVideo;
procedure LowVideo;
procedure NormVideo;
procedure TextMode(mode : integer);
procedure Window(x1, y1, x2, y2 : integer);
procedure Delay(ms : word);
procedure Sound(hz : word);
procedure NoSound;
function KeyPressed : boolean;
function ReadKey : char;
procedure CursorOn;
procedure CursorOff;

implementation

procedure ClrScr; begin end;
procedure ClrEol; begin end;
procedure DelLine; begin end;
procedure InsLine; begin end;
procedure GotoXY(x, y : integer); begin end;
function WhereX : integer; begin WhereX := 1; end;
function WhereY : integer; begin WhereY := 1; end;
procedure TextColor(couleur : byte); begin TextAttr := (TextAttr and $F0) or (couleur and $0F); end;
procedure TextBackground(couleur : byte); begin TextAttr := (TextAttr and $0F) or ((couleur and $07) shl 4); end;
procedure HighVideo; begin TextAttr := TextAttr or $08; end;
procedure LowVideo; begin TextAttr := TextAttr and $F7; end;
procedure NormVideo; begin TextAttr := LightGray; end;
procedure TextMode(mode : integer); begin end;
procedure Window(x1, y1, x2, y2 : integer); begin end;
procedure Delay(ms : word); begin end;
procedure Sound(hz : word); begin end;
procedure NoSound; begin end;
function KeyPressed : boolean; begin KeyPressed := not eof(input); end;
function ReadKey : char;
var c : char;
begin
  if eof(input) then c := #13 else read(c);
  ReadKey := c;
end;
procedure CursorOn; begin end;
procedure CursorOff; begin end;

end.
