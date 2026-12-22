export type PrivateMaterial = {
  id: string; name: string; kind: '.pdf' | '.docx' | '.txt'; size: number; purpose: string; created_at: string; excerpt?: string;
}

export type MaterialsResponse = { items: PrivateMaterial[]; max_file_bytes: number; max_library_bytes: number }
